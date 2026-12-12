#!/usr/bin/env bash
# gitops-repo materialize: parse Helm ConfigMap output and write actual file tree.
# Usage: helm template ... -f values.yaml | ./materialize.sh <output-dir>
# The output directory MUST NOT exist (never-overwrite guarantee).

set -euo pipefail

readonly SCRIPT_NAME="$(basename "$0")"

usage() {
    cat <<EOF
Usage: $SCRIPT_NAME <output-dir>

Parses ConfigMap with TSV data (path<TAB>base64_content) from stdin and materializes
the file tree under <output-dir>. The output directory must not exist.

Environment:
  DRY_RUN=1    Show what would be written without writing.

Examples:
  helm template gitops-repo charts/generators/gitops-repo/v0 \\
    -f charts/generators/gitops-repo/v0/examples/mixed-argocd-flux/organization.yaml \\
    -f charts/generators/gitops-repo/v0/examples/mixed-argocd-flux/clusters.yaml \\
    -f charts/generators/gitops-repo/v0/examples/mixed-argocd-flux/bundles.yaml \\
    | $SCRIPT_NAME staging/gitops-repo-\$(date +%Y%m%d-%H%M%S)

  DRY_RUN=1 helm template ... | $SCRIPT_NAME /tmp/test-tree
EOF
}

log() {
    echo "[$SCRIPT_NAME] $*" >&2
}

err() {
    echo "[$SCRIPT_NAME] ERROR: $*" >&2
}

die() {
    err "$*"
    exit 1
}

validate_path() {
    local path="$1"
    # Reject absolute paths, directory traversal, and empty components
    case "$path" in
        /*) die "absolute path not allowed: $path" ;;
        *..*) die "directory traversal not allowed: $path" ;;
        .|./*|*/./*|*/.) die "dot path component not allowed: $path" ;;
        "") die "empty path not allowed" ;;
    esac
    [[ "$path" =~ ^[a-zA-Z0-9._/-]+$ ]] || die "unsupported path character: $path"
    # Reject paths with empty components (//, leading/trailing /)
    case "$path" in
        *//*) die "empty path component not allowed: $path" ;;
        */) die "trailing slash not allowed: $path" ;;
    esac
}

main() {
    local out_dir="${1:-}"
    [[ -n "$out_dir" ]] || { usage; die "output directory required"; }

    # Never-overwrite guarantee: refuse if output exists
    if [[ -e "$out_dir" || -L "$out_dir" ]]; then
        die "refusing to materialize into existing path: $out_dir"
    fi

    local dry_run="${DRY_RUN:-0}"
    [[ "$dry_run" == "1" ]] && log "DRY RUN: no files will be written"

    # Track seen paths for duplicate detection
    declare -A seen_paths=()
    declare -A seen_dirs=()
    local line_num=0
    local file_count=0
    local dir_count=0

    # Read all stdin, extract the TSV from the ConfigMap data.files.tsv field
    # The input is a YAML ConfigMap. We need to extract the literal block scalar.
    local tsv_content
    tsv_content="$(cat | awk '
        /^data:/ { in_data=1; next }
        in_data && /^  files\.tsv: \|/ { in_tsv=1; next }
        in_tsv && /^    / { print substr($0, 5); next }
        in_tsv && !/^    / { in_tsv=0; in_data=0 }
    ')"

    [[ -n "$tsv_content" ]] || die "no TSV data found in ConfigMap output"

    # Parse TSV lines: path<TAB>base64_content
    # Validate every entry first (paths, duplicates, base64) so a rejected
    # tree leaves no partial output behind.
    local -a entry_paths=() entry_b64=()
    while IFS=$'\t' read -r path b64_content; do
        line_num=$((line_num + 1))

        # Skip empty lines
        [[ -z "$path" ]] && continue

        # Validate path
        validate_path "$path"

        # Duplicate detection
        if [[ -n "${seen_paths[$path]:-}" ]]; then
            die "duplicate path at line $line_num (first seen at line ${seen_paths[$path]}): $path"
        fi
        seen_paths["$path"]=$line_num
        [[ -n "$b64_content" && "$b64_content" =~ ^[A-Za-z0-9+/]*={0,2}$ ]] || die "invalid base64 content at line $line_num"
        printf '%s' "$b64_content" | base64 --decode >/dev/null || die "invalid base64 content at line $line_num"

        entry_paths+=("$path")
        entry_b64+=("$b64_content")
    done <<< "$tsv_content"

    # File-vs-directory conflict: no entry may be both a file and a parent
    # directory of another entry. Check before writing anything so a rejected
    # tree leaves no partial output behind.
    local i j
    for i in "${!entry_paths[@]}"; do
        for j in "${!entry_paths[@]}"; do
            [[ "$i" == "$j" ]] && continue
            if [[ "${entry_paths[$j]}" == "${entry_paths[$i]}"/* ]]; then
                die "file/directory conflict: ${entry_paths[$i]} is both a file and a parent directory of ${entry_paths[$j]}"
            fi
        done
    done

    # Write the validated entries.
    local i
    for i in "${!entry_paths[@]}"; do
        path="${entry_paths[$i]}"
        b64_content="${entry_b64[$i]}"

        # Determine parent directory
        local parent_dir
        parent_dir="$(dirname "$path")"
        [[ "$parent_dir" == "." ]] && parent_dir=""

        # Create parent directories if needed
        if [[ -n "$parent_dir" ]]; then
            local full_parent="$out_dir/$parent_dir"
            if [[ -z "${seen_dirs[$parent_dir]:-}" ]]; then
                seen_dirs["$parent_dir"]=1
                if [[ "$dry_run" == "1" ]]; then
                    log "would create directory: $full_parent"
                else
                    mkdir -p "$full_parent" || die "failed to create directory: $full_parent"
                fi
                dir_count=$((dir_count + 1))
            fi
        fi

        # Decode and write file
        local full_path="$out_dir/$path"
        if [[ "$dry_run" == "1" ]]; then
            local decoded_size
            decoded_size=$(printf '%s' "$b64_content" | base64 --decode | wc -c)
            log "would write file: $full_path ($decoded_size bytes)"
        else
            printf '%s' "$b64_content" | base64 --decode > "$full_path" || die "failed to write file: $full_path"
        fi
        file_count=$((file_count + 1))

    done

    if [[ "$dry_run" == "1" ]]; then
        log "DRY RUN complete: $dir_count directories, $file_count files would be created"
    else
        log "materialization complete: $dir_count directories, $file_count files created under $out_dir"
    fi
}

main "$@"
