#!/usr/bin/env bash
# Install the latest GitHub release for the current user.
set -euo pipefail

publish_opencode_skill() (
    local source=$1 dir=$2 update=$3 dest="$2/structural-search" tmp backup=''
    mkdir -p -- "$dir" || return 1
    tmp=$(mktemp -d -- "$dir/.structural-search.XXXXXXXX") || return 1
    trap 'rm -rf -- "$tmp"' EXIT
    cp -R -- "$source/." "$tmp" || return 1
    if [[ $update == yes ]]; then
        [[ -d $dest && ! -L $dest ]] || return 1
        backup=$(mktemp -d -- "$dir/.structural-search.backup.XXXXXXXX") || return 1
        mv -T -- "$dest" "$backup" || return 1
        echo "Saved previous skill at $backup"
    fi
    if ! mv -Tn -- "$tmp" "$dest" || [[ -d $tmp ]]; then
        if [[ -n $backup ]]; then
            mv -Tn -- "$backup" "$dest"
        fi
        return 1
    fi
    echo "Installed OpenCode skill for TreeMCP $4 at $dest"
)

install_opencode_skill() (
    local source="$1/share/doc/treemcp/integrations/opencode-v2/.opencode/skills/structural-search"
    local version=$2 expected="$3/skill" config=${XDG_CONFIG_HOME:-} dir base dest choice i
    local stamp old action
    local -a roots=() options=() actions=() updates=()
    [[ -f $source/SKILL.md && -f $source/references/cli-call.md ]] || return 1
    cp -R -- "$source" "$expected" || return 1
    printf '%s\n' "$version" > "$expected/.treemcp-version" || return 1
    [[ $config == /* ]] || config="$HOME/.config"
    roots+=("$config/opencode" "$HOME/.claude" "$HOME/.agents")
    dir=$(pwd -P) || return 1
    while :; do
        roots+=("${dir%/}/.opencode")
        if [[ ! $dir -ef $HOME ]]; then
            roots+=("${dir%/}/.claude" "${dir%/}/.agents")
        fi
        [[ $dir != / ]] || break
        dir=${dir%/*}
        dir=${dir:-/}
    done

    for base in "${roots[@]}"; do
        [[ -d $base ]] || continue
        dir="$base/skills"
        # Only create a missing skills directory for OpenCode itself.
        if [[ ! -d $dir ]]; then
            [[ $base == */opencode || $base == */.opencode ]] || continue
            [[ ! -e $dir && ! -L $dir ]] || continue
        fi
        dest="$dir/structural-search"
        action=''
        if [[ -L $dest || -e $dest.md || -L $dest.md || ( -e $dest && ! -d $dest ) ]]; then
            echo "Keeping existing structural-search skill in $dir"
            continue
        elif [[ -d $dest ]]; then
            stamp="$dest/.treemcp-version"
            old=unknown
            if [[ -f $stamp && ! -L $stamp ]]; then
                IFS= read -r -n 64 old < "$stamp" || :
                [[ $old =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || old=unknown
            fi
            if [[ $old == unknown ]] && { [[ ! -f $dest/SKILL.md || -L $dest/SKILL.md ]] ||
                ! grep -q 'TreeMCP' "$dest/SKILL.md"; }; then
                echo "Keeping existing structural-search skill in $dir"
                continue
            fi
            if diff -qr --no-dereference -- "$expected" "$dest" >/dev/null ||
                { [[ $old == unknown ]] && diff -qr --no-dereference -- "$source" "$dest" >/dev/null; }; then
                echo "OpenCode skill matches TreeMCP $version at $dest"
                continue
            fi
            action="Update $old -> $version"
            [[ $old != "$version" ]] || action="Repair $version (files differ)"
            updates+=("${#options[@]}")
        fi
        options+=("$dir")
        actions+=("$action")
    done
    (( ${#options[@]} )) || return 0
    # With curl | bash, stdin still belongs to the script.
    if [[ -t 2 ]] && ( : </dev/tty ) 2>/dev/null; then
        exec </dev/tty
    else
        for i in "${updates[@]}"; do
            echo "Skipped OpenCode skill update at ${options[i]} (${actions[i]})"
        done
        return 0
    fi
    echo "Install the OpenCode structural-search skill for TreeMCP $version?"
    echo '  0) Skip (default)'
    for i in "${!options[@]}"; do
        printf '  %d) %s%s\n' "$((i + 1))" "${options[i]}" "${actions[i]:+  [${actions[i]}]}"
    done
    (( ${#updates[@]} == 0 )) || echo 'Updates keep a backup of the previous skill.'
    (( ${#updates[@]} < 2 )) || echo '  a) Update all existing TreeMCP skills listed above'
    while :; do
        IFS= read -r -p 'Choose [0]: ' choice || return 0
        [[ -n $choice && $choice != 0 ]] || return 0
        if [[ $choice == a && ${#updates[@]} -gt 1 ]]; then
            for i in "${updates[@]}"; do
                publish_opencode_skill "$expected" "${options[i]}" yes "$version" || return 1
            done
            return 0
        fi
        for i in "${!options[@]}"; do
            if [[ $choice == "$((i + 1))" ]]; then
                publish_opencode_skill "$expected" "${options[i]}" "${actions[i]:+yes}" "$version"
                return
            fi
        done
        echo 'Choose a listed option or press Enter to skip.'
    done
)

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

    install_opencode_skill "$target" "$version" "$stage" >&2 ||
        echo 'Could not install the optional OpenCode skill.' >&2
}

install_treemcp
