#!/usr/bin/env bash
# Install the latest GitHub release for the current user.
set -euo pipefail

install_treemcp() {
    if [[ $(uname -s) != Linux || $(uname -m) != x86_64 || ! -x /lib64/ld-linux-x86-64.so.2 ]]; then
        echo 'The TreeMCP Linux release requires x86-64 Linux with glibc.' >&2
        return 1
    fi

    local data_home=${XDG_DATA_HOME:-}
    [[ $data_home == /* ]] || data_home="$HOME/.local/share"
    local root="$data_home/treemcp"
    local bin="$HOME/.local/bin" releases=https://github.com/sigdev2/treemcp/releases
    local line pattern digest='' package version target
    mkdir -p -- "$root" "$bin"
    exec 9>"$root/.install.lock"
    flock -x 9

    # Refuse to replace a command from a different installation.
    if [[ -L "$bin/treemcp" ]]; then
        target=$(readlink -- "$bin/treemcp")
        if [[ $target != "$root"/treemcp-*-Linux/bin/treemcp || ! -f ${target%/bin/treemcp}/.archive-sha256 ]]; then
            echo "Existing $bin/treemcp belongs to another installation." >&2
            return 1
        fi
    elif [[ -e "$bin/treemcp" ]]; then
        echo "Existing $bin/treemcp belongs to another installation." >&2
        return 1
    fi

    stage=$(mktemp -d -- "$root/.install.XXXXXXXX")
    trap 'rm -rf -- "$stage"' EXIT
    curl -fsSL --retry 3 "$releases/latest/download/SHA256SUMS" -o "$stage/SHA256SUMS"
    pattern='^([0-9a-f]{64})  (treemcp-([0-9]+\.[0-9]+\.[0-9]+)-Linux)\.tar\.gz$'
    while IFS= read -r line; do
        if [[ $line =~ $pattern ]]; then
            if [[ -n $digest ]]; then echo 'Ambiguous Linux release manifest.' >&2; return 1; fi
            digest=${BASH_REMATCH[1]} package=${BASH_REMATCH[2]} version=${BASH_REMATCH[3]}
        fi
    done < "$stage/SHA256SUMS"
    if [[ -z $digest ]]; then echo 'Linux archive missing from release manifest.' >&2; return 1; fi

    target="$root/$package"
    curl -fsSL --retry 3 "$releases/download/v$version/$package.tar.gz" -o "$stage/archive"
    if ! (cd "$stage" && printf '%s  archive\n' "$digest" | sha256sum --check --status); then
        echo 'TreeMCP download failed SHA-256 verification.' >&2
        return 1
    fi
    tar -xzf "$stage/archive" -C "$stage"
    printf '%s\n' "$digest" > "$stage/$package/.archive-sha256"
    if [[ -e $target || -L $target ]]; then
        if [[ -L $target || ! -d $target ]] ||
            ! diff --brief --recursive --no-dereference -- "$stage/$package" "$target"; then
            echo "Unexpected contents at $target. Move that directory before retrying." >&2
            return 1
        fi
        "$target/bin/treemcp" --self-check
    else
        "$stage/$package/bin/treemcp" --self-check
        mv -T -- "$stage/$package" "$target"
    fi

    # Rename on the same filesystem as the command, even with a separate XDG data mount.
    link_stage=$(mktemp -d -- "$bin/.treemcp.XXXXXXXX")
    trap 'rm -rf -- "$stage" "$link_stage"' EXIT
    ln -s -- "$target/bin/treemcp" "$link_stage/treemcp"

    if [[ :$PATH: != *":$bin:"* ]]; then
        local profile file
        local path_line='case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) export PATH="$HOME/.local/bin:$PATH" ;; esac'
        for profile in "$HOME/.bash_profile" "$HOME/.bash_login" "$HOME/.profile"; do
            [[ ! -f $profile ]] || break
        done
        for file in "$profile" "$HOME/.bashrc"; do
            if [[ ! -f $file ]] || ! grep -Fqx -- "$path_line" "$file"; then
                printf '\n# TreeMCP user commands\n%s\n' "$path_line" >> "$file"
            fi
        done
    fi
    mv -Tf -- "$link_stage/treemcp" "$bin/treemcp"
    echo "Installed TreeMCP $version at $bin/treemcp"
}

install_treemcp
