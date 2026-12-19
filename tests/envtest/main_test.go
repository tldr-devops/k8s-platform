package main

import (
	"strings"
	"testing"

	apiextensionsv1 "k8s.io/apiextensions-apiserver/pkg/apis/apiextensions/v1"
	"k8s.io/apimachinery/pkg/apis/meta/v1/unstructured"
)

func TestDecodeDocuments(t *testing.T) {
	documents, err := decodeDocuments([]byte("apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: sample\n---\nkind: Service\napiVersion: v1\nmetadata:\n  name: sample\n"))
	if err != nil {
		t.Fatalf("decodeDocuments returned error: %v", err)
	}
	if len(documents) != 2 || documents[0].GetKind() != "ConfigMap" || documents[1].GetKind() != "Service" {
		t.Fatalf("unexpected decoded documents: %#v", documents)
	}
}

func TestDecodeJSONResourceArray(t *testing.T) {
	documents, err := decodeDocuments([]byte(`[{"apiVersion":"apiextensions.k8s.io/v1","kind":"CustomResourceDefinition","metadata":{"name":"samples.example.invalid"}},{"apiVersion":"v1","kind":"ConfigMap","metadata":{"name":"sample"}}]`))
	if err != nil {
		t.Fatalf("decodeDocuments returned error: %v", err)
	}
	if len(documents) != 2 || documents[0].GetKind() != "CustomResourceDefinition" || documents[1].GetKind() != "ConfigMap" {
		t.Fatalf("unexpected decoded documents: %#v", documents)
	}
}

func TestStrictDryRunArgs(t *testing.T) {
	args := strictDryRunArgs()
	joined := strings.Join(args, " ")
	for _, expected := range []string{"--server-side", "--validate=strict", "--dry-run=server", "-f -"} {
		if !strings.Contains(joined, expected) {
			t.Errorf("strict dry-run args do not include %q: %s", expected, joined)
		}
	}
}

func TestKindServerCommandsUseTheExplicitContext(t *testing.T) {
	args := kubectlArgs("/private/run.kubeconfig", "kind-platform-ci-123-456-1-37", strictDryRunArgs())
	joined := strings.Join(args, " ")
	for _, expected := range []string{
		"--kubeconfig /private/run.kubeconfig",
		"--context kind-platform-ci-123-456-1-37",
		"--dry-run=server",
	} {
		if !strings.Contains(joined, expected) {
			t.Errorf("kind API command does not include %q: %s", expected, joined)
		}
	}
	if got := strings.Join(kubectlArgs("/tmp/envtest.kubeconfig", "", strictDryRunArgs()), " "); strings.Contains(got, "--context") {
		t.Fatalf("envtest mode unexpectedly selected an external context: %s", got)
	}
}

func TestSelectedCRDsAreInstalledAndWaitedBeforeDryRuns(t *testing.T) {
	apply := strings.Join(crdRegistrationArgs(), " ")
	if !strings.Contains(apply, "--server-side") || !strings.Contains(apply, "--validate=strict") || strings.Contains(apply, "--dry-run") {
		t.Fatalf("selected CRD setup must register definitions in the disposable cluster: %s", apply)
	}
	wait := strings.Join(crdEstablishedArgs("samples.example.invalid"), " ")
	for _, expected := range []string{"--for=condition=Established", "crd/samples.example.invalid"} {
		if !strings.Contains(wait, expected) {
			t.Errorf("selected CRD wait does not include %q: %s", expected, wait)
		}
	}
}

func TestAPIServerVersionPatternRejectsUnreportedOrMalformedVersion(t *testing.T) {
	for _, version := range []string{"v1.37.0", "v1.36.4-rc.1", "v1.35.8+vendor"} {
		if !apiServerVersionPattern.MatchString(version) {
			t.Errorf("valid API server gitVersion %q was rejected", version)
		}
	}
	for _, version := range []string{"", "1.37.0", "v1.37", "v1.37.0/other"} {
		if apiServerVersionPattern.MatchString(version) {
			t.Errorf("malformed API server gitVersion %q was accepted", version)
		}
	}
}

func TestKubectlClientSkewRemainsWithinOneMinor(t *testing.T) {
	for _, versions := range [][2]string{{"v1.35.10", "v1.36.4"}, {"v1.36.0", "v1.37.0"}, {"v1.36.0", "v1.36.4"}} {
		if !kubectlServerSkewSupported(versions[0], versions[1]) {
			t.Errorf("supported kubectl/server versions rejected: %v", versions)
		}
	}
	for _, versions := range [][2]string{{"v1.36.0", "v1.38.0"}, {"v1.35.10", "v1.37.0"}} {
		if kubectlServerSkewSupported(versions[0], versions[1]) {
			t.Errorf("out-of-skew kubectl/server versions accepted: %v", versions)
		}
	}
}

func TestCRDDryRunForcesOnlyEphemeralFieldOwnership(t *testing.T) {
	args := strings.Join(strictCRDDryRunArgs(), " ")
	for _, expected := range []string{"--server-side", "--force-conflicts", "--validate=strict", "--dry-run=server"} {
		if !strings.Contains(args, expected) {
			t.Errorf("CRD dry-run args do not include %q: %s", expected, args)
		}
	}
}

func TestClassifyUnvalidatedRequiresMissingOrUnavailableAPI(t *testing.T) {
	identity := resourceIdentity{group: "example.invalid", version: "v1", kind: "Sample"}
	if reason, ok := classifyUnvalidated(identity, map[string]crdSource{}, "no matches for kind \"Sample\" in version \"example.invalid/v1\""); !ok || reason != "CRDNotVendoredOrLocked" {
		t.Fatalf("missing CRD was not explicit: reason=%q ok=%v", reason, ok)
	}
	if reason, ok := classifyUnvalidated(identity, map[string]crdSource{}, "Error from server (Invalid): field spec.unknown is not supported"); ok {
		t.Fatalf("server schema rejection must not be classified as unvalidated: reason=%q", reason)
	}
}

func TestClassifyServerRejectionKeepsOnlyFieldPath(t *testing.T) {
	reason, field := classifyServerRejection(`The ConfigMap "sample" is invalid: metadata.name: Invalid value: "bad_name": invalid resource name`)
	if reason != "InvalidObject" || field != "metadata.name" {
		t.Fatalf("unexpected sanitized rejection: reason=%q field=%q", reason, field)
	}
}

func TestCRDVersionAndWebhookClassification(t *testing.T) {
	crd := &apiextensionsv1.CustomResourceDefinition{}
	crd.Name = "samples.example.invalid"
	crd.Spec.Group = "example.invalid"
	crd.Spec.Names.Kind = "Sample"
	crd.Spec.Versions = []apiextensionsv1.CustomResourceDefinitionVersion{{Name: "v1", Served: true, Storage: true}}
	record := crdSource{crd: crd, source: "fixture"}
	identity := resourceIdentity{group: "example.invalid", version: "v2", kind: "Sample"}
	if reason, ok := classifyUnvalidated(identity, map[string]crdSource{"example.invalid/Sample": record}, "no matches for kind \"Sample\""); !ok || reason != "CRDVersionNotServed" {
		t.Fatalf("unserved CRD version was not explicit: reason=%q ok=%v", reason, ok)
	}
	crd.Spec.Conversion = &apiextensionsv1.CustomResourceConversion{Strategy: apiextensionsv1.WebhookConverter}
	crd.Spec.Versions = append(crd.Spec.Versions, apiextensionsv1.CustomResourceDefinitionVersion{Name: "v2", Served: true, Storage: false})
	identity.version = "v2"
	if !crdUsesUnavailableConversion(crd, "v2") {
		t.Fatal("non-storage version with webhook conversion should be unavailable without a webhook")
	}
	if reason, skip := preflightUnvalidated(identity, map[string]crdSource{"example.invalid/Sample": record}); !skip || reason != "ConversionWebhookUnavailable" {
		t.Fatalf("conversion webhook dependency was not preflighted: reason=%q skip=%v", reason, skip)
	}
}

func TestIdentityKeyAndLoopbackEndpoint(t *testing.T) {
	identity, err := identityFor(&unstructured.Unstructured{Object: map[string]any{
		"apiVersion": "argoproj.io/v1alpha1", "kind": "Application",
	}})
	if err != nil || identity.key() != "argoproj.io/v1alpha1/Application" {
		t.Fatalf("unexpected identity: %#v err=%v", identity, err)
	}
	if !isLoopbackHTTPS("https://127.0.0.1:12345") || isLoopbackHTTPS("https://192.0.2.1:6443") {
		t.Fatal("endpoint isolation check did not distinguish loopback from remote endpoints")
	}
}
