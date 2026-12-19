package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"time"

	apiextensionsv1 "k8s.io/apiextensions-apiserver/pkg/apis/apiextensions/v1"
	"k8s.io/apimachinery/pkg/apis/meta/v1/unstructured"
	"k8s.io/apimachinery/pkg/runtime/schema"
	utilyaml "k8s.io/apimachinery/pkg/util/yaml"
	"sigs.k8s.io/controller-runtime/pkg/envtest"
)

const (
	fieldManager          = "k8s-platform-envtest"
	customResourceDefAPI  = "apiextensions.k8s.io/v1"
	customResourceDefKind = "CustomResourceDefinition"
)

type fixture struct {
	name    string
	objects []*unstructured.Unstructured
}

type emptyFixture struct {
	name   string
	reason string
}

type crdSource struct {
	crd    *apiextensionsv1.CustomResourceDefinition
	source string
}

type unvalidatedEntry struct {
	Reason string `json:"reason"`
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintf(os.Stderr, "[envtest] failed reason=%v\n", err)
		os.Exit(1)
	}
}

func run() (result error) {
	var (
		chartRoot       = flag.String("chart-root", "", "read-only repository root")
		renderDir       = flag.String("render-dir", "", "positive Kubernetes render corpus")
		assetsDir       = flag.String("assets-dir", "", "verified envtest asset directory")
		unvalidatedPath = flag.String("known-unvalidated", "", "explicitly unvalidated GVK inventory")
		emptyPath       = flag.String("known-empty", "", "explicitly empty render fixture inventory")
	)
	flag.Parse()
	if flag.NArg() != 0 || *chartRoot == "" || *renderDir == "" || *assetsDir == "" {
		return errors.New("arguments must provide chart-root, render-dir, and assets-dir")
	}

	// This runner never reads ambient kubeconfig or selects an existing cluster.
	for _, key := range []string{"KUBECONFIG", "KUBEBUILDER_ASSETS", "USE_EXISTING_CLUSTER"} {
		_ = os.Unsetenv(key)
	}

	root, err := filepath.Abs(*chartRoot)
	if err != nil {
		return errors.New("invalid chart-root")
	}
	renderPath, err := filepath.Abs(*renderDir)
	if err != nil {
		return errors.New("invalid render-dir")
	}
	assetsPath, err := filepath.Abs(*assetsDir)
	if err != nil {
		return errors.New("invalid assets-dir")
	}
	if *unvalidatedPath == "" {
		*unvalidatedPath = filepath.Join(root, "tests", "envtest", "known-unvalidated.json")
	}
	if *emptyPath == "" {
		*emptyPath = filepath.Join(root, "tests", "envtest", "known-empty-fixtures.json")
	}
	knownUnvalidated, err := filepath.Abs(*unvalidatedPath)
	if err != nil {
		return errors.New("invalid known-unvalidated path")
	}
	knownEmpty, err := filepath.Abs(*emptyPath)
	if err != nil {
		return errors.New("invalid known-empty path")
	}
	for _, name := range []string{"etcd", "kube-apiserver", "kubectl"} {
		info, statErr := os.Stat(filepath.Join(assetsPath, name))
		if statErr != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0111 == 0 {
			return fmt.Errorf("verified asset unavailable: %s", name)
		}
	}

	expected, err := loadExpectedUnvalidated(knownUnvalidated)
	if err != nil {
		return err
	}
	expectedEmpty, err := loadExpectedEmpty(knownEmpty)
	if err != nil {
		return err
	}
	fixtures, emptyFixtures, err := loadCorpus(renderPath, expectedEmpty)
	if err != nil {
		return err
	}
	for _, item := range emptyFixtures {
		fmt.Printf("[envtest] excluded-empty fixture=%s reason=%s\n", item.name, item.reason)
	}
	if err := requireSecureBaselineFixtures(fixtures); err != nil {
		return err
	}

	crds, crdByGroupKind, err := loadCRDs(filepath.Join(root, "charts"), fixtures)
	if err != nil {
		return err
	}
	selectedCRDs := selectCRDs(fixtures, crds, crdByGroupKind)
	fmt.Printf("[envtest] corpus fixtures=%d empty=%d objects=%d crds_available=%d crds_registered=%d\n",
		len(fixtures), len(emptyFixtures), countObjects(fixtures), len(crds), len(selectedCRDs))

	useExistingCluster := false
	environment := &envtest.Environment{
		BinaryAssetsDirectory:    assetsPath,
		DownloadBinaryAssets:     false,
		UseExistingCluster:       &useExistingCluster,
		AttachControlPlaneOutput: false,
		ControlPlaneStartTimeout: 2 * time.Minute,
		ControlPlaneStopTimeout:  30 * time.Second,
		CRDs:                     selectedCRDs,
	}
	workDir, err := os.MkdirTemp("/tmp", "k8s-platform-envtest-")
	if err != nil {
		return errors.New("temporary API test directory unavailable")
	}
	defer os.RemoveAll(workDir)
	if err := os.Chmod(workDir, 0700); err != nil {
		return errors.New("temporary API test directory permissions failed")
	}
	runtimeAssets := filepath.Join(workDir, "assets")
	if err := os.Mkdir(runtimeAssets, 0700); err != nil {
		return errors.New("temporary envtest asset directory unavailable")
	}
	for _, name := range []string{"etcd", "kube-apiserver", "kubectl"} {
		if err := copyExecutable(filepath.Join(assetsPath, name), filepath.Join(runtimeAssets, name)); err != nil {
			return fmt.Errorf("verified envtest asset could not be staged: %s", name)
		}
	}
	sanitizeEnvironment(workDir)
	environment.BinaryAssetsDirectory = runtimeAssets
	config, err := environment.Start()
	if err != nil {
		return fmt.Errorf("fresh envtest control plane failed to start: %w", err)
	}
	defer func() {
		if stopErr := environment.Stop(); stopErr != nil && result == nil {
			result = errors.New("fresh envtest control plane failed to stop cleanly")
		}
	}()
	if config == nil || !isLoopbackHTTPS(config.Host) {
		return errors.New("envtest endpoint is not a loopback HTTPS endpoint")
	}

	if len(environment.KubeConfig) == 0 {
		return errors.New("envtest did not provide an isolated kubeconfig")
	}
	kubeconfig := filepath.Join(workDir, "kubeconfig")
	if err := os.WriteFile(kubeconfig, environment.KubeConfig, 0600); err != nil {
		return errors.New("temporary envtest kubeconfig could not be written")
	}

	kubectl := filepath.Join(runtimeAssets, "kubectl")
	namespaces := namespacesFor(fixtures)
	for _, namespace := range namespaces {
		if namespace == "default" {
			continue
		}
		object := map[string]any{
			"apiVersion": "v1",
			"kind":       "Namespace",
			"metadata":   map[string]any{"name": namespace},
		}
		body, marshalErr := json.Marshal(object)
		if marshalErr != nil {
			return errors.New("namespace setup object could not be encoded")
		}
		if _, err := runKubectl(kubectl, kubeconfig, workDir, body, setupNamespaceArgs()); err != nil {
			fmt.Printf("[envtest] namespace-setup-failed name=%s\n", namespace)
			return errors.New("isolated namespace setup failed")
		}
	}

	seenUnvalidated := make(map[string]bool)
	unknownUnvalidated := make(map[string]bool)
	recordUnvalidated := func(item fixture, index int, object *unstructured.Unstructured, gvk resourceIdentity, reason string) {
		key := gvk.key()
		entry, expected := expected[key]
		fmt.Printf("[envtest] unvalidated fixture=%s object=%d apiVersion=%s kind=%s reason=%s\n",
			item.name, index+1, object.GetAPIVersion(), object.GetKind(), reason)
		seenUnvalidated[key] = true
		if !expected || entry.Reason != reason {
			unknownUnvalidated[key] = true
		}
	}
	validated := 0
	rejected := 0
	for _, item := range fixtures {
		for index, object := range item.objects {
			gvk, gvkErr := identityFor(object)
			if gvkErr != nil {
				return fmt.Errorf("fixture %s object %d has invalid identity", item.name, index+1)
			}
			body, marshalErr := json.Marshal(object.Object)
			if marshalErr != nil {
				return fmt.Errorf("fixture %s object %d could not be encoded", item.name, index+1)
			}
			if reason, unavailable := preflightUnvalidated(gvk, crdByGroupKind); unavailable {
				recordUnvalidated(item, index, object, gvk, reason)
				continue
			}
			args := strictDryRunArgs()
			if object.GetAPIVersion() == customResourceDefAPI && object.GetKind() == customResourceDefKind {
				// The envtest installer owns these fields; force only this non-persisting probe.
				args = strictCRDDryRunArgs()
			}
			stderr, applyErr := runKubectl(kubectl, kubeconfig, workDir, body, args)
			if applyErr == nil {
				validated++
				continue
			}

			reason, unvalidated := classifyUnvalidated(gvk, crdByGroupKind, string(stderr))
			if !unvalidated {
				rejection, field := classifyServerRejection(string(stderr))
				fmt.Printf("[envtest] rejected fixture=%s object=%d apiVersion=%s kind=%s reason=%s field=%s\n",
					item.name, index+1, object.GetAPIVersion(), object.GetKind(), rejection, field)
				rejected++
				continue
			}
			recordUnvalidated(item, index, object, gvk, reason)
		}
	}

	for key, entry := range expected {
		if !seenUnvalidated[key] {
			fmt.Printf("[envtest] stale-unvalidated apiVersionKind=%s expectedReason=%s\n", key, entry.Reason)
			unknownUnvalidated[key] = true
		}
	}
	status := "complete"
	if len(seenUnvalidated) != 0 {
		status = "partial"
	}
	fmt.Printf("[envtest] result=%s envtest_version=1.36.0 strict_dry_runs=%d rejected=%d unvalidated_objects=%d unvalidated_kinds=%d\n",
		status, validated, rejected, countUnvalidated(fixtures, seenUnvalidated), len(seenUnvalidated))
	if len(unknownUnvalidated) != 0 {
		keys := make([]string, 0, len(unknownUnvalidated))
		for key := range unknownUnvalidated {
			keys = append(keys, key)
		}
		sort.Strings(keys)
		return fmt.Errorf("unvalidated-kind inventory changed: %s", strings.Join(keys, ","))
	}
	if rejected != 0 {
		return fmt.Errorf("strict server dry-run rejected %d resources", rejected)
	}
	return nil
}

func loadExpectedUnvalidated(path string) (map[string]unvalidatedEntry, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, errors.New("known-unvalidated inventory is unavailable")
	}
	var entries map[string]unvalidatedEntry
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&entries); err != nil || entries == nil {
		return nil, errors.New("known-unvalidated inventory is invalid")
	}
	if err := decoder.Decode(new(any)); err != io.EOF {
		return nil, errors.New("known-unvalidated inventory has trailing data")
	}
	for key, entry := range entries {
		if !strings.Contains(key, "/") || strings.TrimSpace(entry.Reason) == "" {
			return nil, errors.New("known-unvalidated inventory contains an invalid entry")
		}
	}
	return entries, nil
}

func loadExpectedEmpty(path string) (map[string]unvalidatedEntry, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, errors.New("known-empty fixture inventory is unavailable")
	}
	var entries map[string]unvalidatedEntry
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&entries); err != nil || entries == nil {
		return nil, errors.New("known-empty fixture inventory is invalid")
	}
	if err := decoder.Decode(new(any)); err != io.EOF {
		return nil, errors.New("known-empty fixture inventory has trailing data")
	}
	for name, entry := range entries {
		if filepath.Ext(name) != ".yaml" || filepath.Base(name) != name || strings.TrimSpace(entry.Reason) == "" {
			return nil, errors.New("known-empty fixture inventory contains an invalid entry")
		}
	}
	return entries, nil
}

func loadCorpus(renderDir string, expectedEmpty map[string]unvalidatedEntry) ([]fixture, []emptyFixture, error) {
	entries, err := os.ReadDir(renderDir)
	if err != nil {
		return nil, nil, errors.New("Kubernetes 1.36 render corpus is unavailable")
	}
	var fixtures []fixture
	var empty []emptyFixture
	seenEmpty := make(map[string]bool)
	for _, entry := range entries {
		if entry.IsDir() || (filepath.Ext(entry.Name()) != ".yaml" && filepath.Ext(entry.Name()) != ".yml") {
			continue
		}
		path := filepath.Join(renderDir, entry.Name())
		data, err := os.ReadFile(path)
		if err != nil {
			return nil, nil, fmt.Errorf("render fixture %s could not be read", entry.Name())
		}
		objects, err := decodeDocuments(data)
		if err != nil {
			return nil, nil, fmt.Errorf("render fixture %s is invalid YAML", entry.Name())
		}
		if len(objects) == 0 {
			known, ok := expectedEmpty[entry.Name()]
			if !ok {
				return nil, nil, fmt.Errorf("unexpected empty render fixture %s", entry.Name())
			}
			empty = append(empty, emptyFixture{name: entry.Name(), reason: known.Reason})
			seenEmpty[entry.Name()] = true
			continue
		}
		for index, object := range objects {
			if _, err := identityFor(object); err != nil {
				return nil, nil, fmt.Errorf("render fixture %s object %d has invalid identity", entry.Name(), index+1)
			}
			if object.GetName() == "" && object.GetGenerateName() == "" {
				return nil, nil, fmt.Errorf("render fixture %s object %d has no name", entry.Name(), index+1)
			}
		}
		fixtures = append(fixtures, fixture{name: entry.Name(), objects: objects})
	}
	if len(fixtures) == 0 {
		return nil, nil, errors.New("Kubernetes 1.36 render corpus has no positive fixtures")
	}
	for name := range expectedEmpty {
		if !seenEmpty[name] {
			return nil, nil, fmt.Errorf("known-empty fixture is missing from corpus: %s", name)
		}
	}
	sort.Slice(empty, func(i, j int) bool { return empty[i].name < empty[j].name })
	return fixtures, empty, nil
}

func decodeDocuments(data []byte) ([]*unstructured.Unstructured, error) {
	trimmed := bytes.TrimSpace(data)
	if len(trimmed) > 0 && trimmed[0] == '[' {
		var values []map[string]any
		if err := json.Unmarshal(trimmed, &values); err != nil {
			return nil, err
		}
		objects := make([]*unstructured.Unstructured, 0, len(values))
		for _, value := range values {
			if len(value) != 0 {
				objects = append(objects, &unstructured.Unstructured{Object: value})
			}
		}
		return objects, nil
	}
	decoder := utilyaml.NewYAMLOrJSONDecoder(bufio.NewReader(bytes.NewReader(data)), 4096)
	var objects []*unstructured.Unstructured
	for {
		var value map[string]any
		err := decoder.Decode(&value)
		if err == io.EOF {
			return objects, nil
		}
		if err != nil {
			return nil, err
		}
		if len(value) == 0 {
			continue
		}
		objects = append(objects, &unstructured.Unstructured{Object: value})
	}
}

func requireSecureBaselineFixtures(fixtures []fixture) error {
	required := map[string]bool{
		"secure-baseline-applications.yaml": false,
		"secure-baseline-security.yaml":     false,
		"secure-baseline-tenants.yaml":      false,
	}
	for _, item := range fixtures {
		if _, ok := required[item.name]; ok {
			required[item.name] = true
		}
	}
	var missing []string
	for name, found := range required {
		if !found {
			missing = append(missing, name)
		}
	}
	if len(missing) != 0 {
		sort.Strings(missing)
		return fmt.Errorf("secure-baseline render fixtures missing: %s", strings.Join(missing, ","))
	}
	return nil
}

func loadCRDs(chartDir string, fixtures []fixture) (map[string]crdSource, map[string]crdSource, error) {
	byName := make(map[string]crdSource)
	byGroupKind := make(map[string]crdSource)
	add := func(object *unstructured.Unstructured, source string) error {
		if object.GetAPIVersion() != customResourceDefAPI || object.GetKind() != customResourceDefKind {
			return nil
		}
		data, err := json.Marshal(object.Object)
		if err != nil {
			return fmt.Errorf("CRD at %s could not be encoded", source)
		}
		var crd apiextensionsv1.CustomResourceDefinition
		if err := json.Unmarshal(data, &crd); err != nil {
			return fmt.Errorf("CRD at %s is invalid", source)
		}
		if crd.Name == "" || crd.Spec.Group == "" || crd.Spec.Names.Kind == "" || len(crd.Spec.Versions) == 0 {
			return fmt.Errorf("CRD at %s has incomplete identity", source)
		}
		groupKind := crdGroupKind(crd.Spec.Group, crd.Spec.Names.Kind)
		if previous, ok := byName[crd.Name]; ok {
			if !reflect.DeepEqual(previous.crd.Spec, crd.Spec) {
				return fmt.Errorf("conflicting locked CRD schemas for %s (%s, %s)", crd.Name, previous.source, source)
			}
			return nil
		}
		if previous, ok := byGroupKind[groupKind]; ok && previous.crd.Name != crd.Name {
			return fmt.Errorf("multiple vendored CRDs claim %s (%s, %s)", groupKind, previous.source, source)
		}
		record := crdSource{crd: &crd, source: source}
		byName[crd.Name] = record
		byGroupKind[groupKind] = record
		return nil
	}

	if info, err := os.Stat(chartDir); err != nil || !info.IsDir() {
		return nil, nil, errors.New("chart source directory is unavailable")
	}
	err := filepath.WalkDir(chartDir, func(path string, entry os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		if entry.IsDir() {
			if strings.HasPrefix(entry.Name(), "tmpcharts-") || entry.Name() == "templates" {
				return filepath.SkipDir
			}
			return nil
		}
		ext := strings.ToLower(filepath.Ext(entry.Name()))
		if ext != ".yaml" && ext != ".yml" && ext != ".json" {
			return nil
		}
		data, err := os.ReadFile(path)
		if err != nil {
			return fmt.Errorf("CRD source %s could not be read", filepath.Base(path))
		}
		if !bytes.Contains(data, []byte(customResourceDefKind)) {
			return nil
		}
		objects, err := decodeDocuments(data)
		if err != nil {
			return fmt.Errorf("CRD source %s is invalid YAML", filepath.Base(path))
		}
		for _, object := range objects {
			if err := add(object, path); err != nil {
				return err
			}
		}
		return nil
	})
	if err != nil {
		return nil, nil, err
	}
	for _, item := range fixtures {
		for _, object := range item.objects {
			if err := add(object, "build/render/1.36/"+item.name); err != nil {
				return nil, nil, err
			}
		}
	}
	return byName, byGroupKind, nil
}

func selectCRDs(fixtures []fixture, byName, byGroupKind map[string]crdSource) []*apiextensionsv1.CustomResourceDefinition {
	selected := make(map[string]*apiextensionsv1.CustomResourceDefinition)
	for _, item := range fixtures {
		for _, object := range item.objects {
			if object.GetKind() == customResourceDefKind && object.GetAPIVersion() == customResourceDefAPI {
				if record, ok := byName[object.GetName()]; ok {
					selected[record.crd.Name] = record.crd
				}
				continue
			}
			gvk, err := identityFor(object)
			if err != nil {
				continue
			}
			record, ok := byGroupKind[crdGroupKind(gvk.group, gvk.kind)]
			if ok && crdServesVersion(record.crd, gvk.version) {
				selected[record.crd.Name] = record.crd
			}
		}
	}
	keys := make([]string, 0, len(selected))
	for name := range selected {
		keys = append(keys, name)
	}
	sort.Strings(keys)
	result := make([]*apiextensionsv1.CustomResourceDefinition, 0, len(keys))
	for _, name := range keys {
		result = append(result, selected[name])
	}
	return result
}

func identityFor(object *unstructured.Unstructured) (resourceIdentity, error) {
	if object.GetAPIVersion() == "" || object.GetKind() == "" {
		return resourceIdentity{}, errors.New("apiVersion and kind are required")
	}
	groupVersion, err := schema.ParseGroupVersion(object.GetAPIVersion())
	if err != nil || groupVersion.Version == "" {
		return resourceIdentity{}, errors.New("invalid apiVersion")
	}
	return resourceIdentity{group: groupVersion.Group, version: groupVersion.Version, kind: object.GetKind()}, nil
}

type resourceIdentity struct {
	group   string
	version string
	kind    string
}

func (identity resourceIdentity) key() string {
	apiVersion := identity.version
	if identity.group != "" {
		apiVersion = identity.group + "/" + identity.version
	}
	return apiVersion + "/" + identity.kind
}

func crdGroupKind(group, kind string) string {
	return group + "/" + kind
}

func crdServesVersion(crd *apiextensionsv1.CustomResourceDefinition, version string) bool {
	for _, item := range crd.Spec.Versions {
		if item.Name == version && item.Served {
			return true
		}
	}
	return false
}

func crdUsesUnavailableConversion(crd *apiextensionsv1.CustomResourceDefinition, version string) bool {
	if crd.Spec.Conversion == nil || crd.Spec.Conversion.Strategy != apiextensionsv1.WebhookConverter {
		return false
	}
	for _, item := range crd.Spec.Versions {
		if item.Name == version {
			return !item.Storage
		}
	}
	return false
}

func preflightUnvalidated(identity resourceIdentity, byGroupKind map[string]crdSource) (string, bool) {
	record, ok := byGroupKind[crdGroupKind(identity.group, identity.kind)]
	if !ok {
		return "", false
	}
	if !crdServesVersion(record.crd, identity.version) {
		return "CRDVersionNotServed", true
	}
	if crdUsesUnavailableConversion(record.crd, identity.version) {
		return "ConversionWebhookUnavailable", true
	}
	return "", false
}

func classifyUnvalidated(identity resourceIdentity, byGroupKind map[string]crdSource, stderr string) (string, bool) {
	lower := strings.ToLower(stderr)
	if strings.Contains(lower, "conversion webhook") || strings.Contains(lower, "failed calling webhook") {
		if record, ok := byGroupKind[crdGroupKind(identity.group, identity.kind)]; ok && crdUsesUnavailableConversion(record.crd, identity.version) {
			return "ConversionWebhookUnavailable", true
		}
	}
	if !strings.Contains(lower, "no matches for kind") && !strings.Contains(lower, "doesn't have a resource type") {
		return "", false
	}
	if record, ok := byGroupKind[crdGroupKind(identity.group, identity.kind)]; ok {
		if !crdServesVersion(record.crd, identity.version) {
			return "CRDVersionNotServed", true
		}
		return "CRDRegistrationUnavailable", true
	}
	return "CRDNotVendoredOrLocked", true
}

func classifyServerRejection(stderr string) (string, string) {
	lower := strings.ToLower(stderr)
	if index := strings.Index(lower, " is invalid: "); index >= 0 {
		rest := strings.TrimSpace(stderr[index+len(" is invalid: "):])
		field := strings.TrimSpace(strings.SplitN(rest, ":", 2)[0])
		if safeFieldPath(field) {
			return "InvalidObject", field
		}
		return "InvalidObject", ""
	}
	if strings.Contains(lower, "forbidden") {
		return "Forbidden", ""
	}
	return "ServerDryRunRejected", ""
}

func safeFieldPath(field string) bool {
	if field == "" || len(field) > 128 {
		return false
	}
	for _, character := range field {
		if (character >= 'a' && character <= 'z') ||
			(character >= 'A' && character <= 'Z') ||
			(character >= '0' && character <= '9') ||
			strings.ContainsRune("._/-[]*", character) {
			continue
		}
		return false
	}
	return true
}

func namespacesFor(fixtures []fixture) []string {
	namespaces := map[string]bool{"default": true}
	for _, item := range fixtures {
		for _, object := range item.objects {
			if namespace := object.GetNamespace(); namespace != "" {
				namespaces[namespace] = true
			}
			if object.GetKind() == "Namespace" && object.GetAPIVersion() == "v1" && object.GetName() != "" {
				namespaces[object.GetName()] = true
			}
		}
	}
	result := make([]string, 0, len(namespaces))
	for name := range namespaces {
		result = append(result, name)
	}
	sort.Strings(result)
	return result
}

func setupNamespaceArgs() []string {
	return []string{"apply", "--server-side", "--field-manager=" + fieldManager, "--validate=strict", "-f", "-"}
}

func strictDryRunArgs() []string {
	return []string{"apply", "--server-side", "--field-manager=" + fieldManager, "--validate=strict", "--dry-run=server", "-f", "-"}
}

func strictCRDDryRunArgs() []string {
	return []string{"apply", "--server-side", "--force-conflicts", "--field-manager=" + fieldManager, "--validate=strict", "--dry-run=server", "-f", "-"}
}

func runKubectl(kubectl, kubeconfig, home string, input []byte, args []string) ([]byte, error) {
	fullArgs := []string{"--kubeconfig", kubeconfig}
	fullArgs = append(fullArgs, args...)
	command := exec.Command(kubectl, fullArgs...)
	command.Env = []string{"HOME=" + home, "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"}
	command.Stdin = bytes.NewReader(input)
	var stderr bytes.Buffer
	command.Stdout = io.Discard
	command.Stderr = &stderr
	err := command.Run()
	return stderr.Bytes(), err
}

func sanitizeEnvironment(home string) {
	path := "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
	os.Clearenv()
	_ = os.Setenv("HOME", home)
	_ = os.Setenv("TMPDIR", "/tmp")
	_ = os.Setenv("PATH", path)
}

func copyExecutable(source, destination string) error {
	input, err := os.Open(source)
	if err != nil {
		return err
	}
	defer input.Close()
	output, err := os.OpenFile(destination, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0700)
	if err != nil {
		return err
	}
	if _, err := io.Copy(output, input); err != nil {
		_ = output.Close()
		return err
	}
	if err := output.Close(); err != nil {
		return err
	}
	return os.Chmod(destination, 0700)
}

func countObjects(fixtures []fixture) int {
	total := 0
	for _, item := range fixtures {
		total += len(item.objects)
	}
	return total
}

func countUnvalidated(fixtures []fixture, seen map[string]bool) int {
	count := 0
	for _, item := range fixtures {
		for _, object := range item.objects {
			identity, err := identityFor(object)
			if err != nil || !seen[identity.key()] {
				continue
			}
			count++
		}
	}
	return count
}

func isLoopbackHTTPS(address string) bool {
	parsed, err := url.Parse(address)
	if err != nil || parsed.Scheme != "https" || parsed.Hostname() == "" {
		return false
	}
	if strings.EqualFold(parsed.Hostname(), "localhost") {
		return true
	}
	ip := net.ParseIP(parsed.Hostname())
	return ip != nil && ip.IsLoopback()
}
