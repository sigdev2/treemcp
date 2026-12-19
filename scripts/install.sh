#!/usr/bin/env bash
# Install the matching GitHub release for the current user.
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

ensure_openssl() {
    if command -v openssl >/dev/null; then return 0; fi

    local answer
    local -a install
    if command -v apt-get >/dev/null; then
        install=(apt-get install openssl)
    elif command -v dnf >/dev/null; then
        install=(dnf install openssl)
    elif command -v yum >/dev/null; then
        install=(yum install openssl)
    elif command -v zypper >/dev/null; then
        install=(zypper install openssl)
    elif command -v pacman >/dev/null; then
        install=(pacman -S --needed openssl)
    else
        echo 'Install OpenSSL with your system package manager, then rerun the installer.' >&2
        return 1
    fi
    if (( EUID != 0 )); then
        if ! command -v sudo >/dev/null; then
            echo 'Please ask an administrator to install OpenSSL, then rerun the installer.' >&2
            return 1
        fi
        install=(sudo -- "${install[@]}")
    fi

    # When piped to bash, stdin contains the installer itself. Only a person at
    # the controlling terminal can approve a system-wide package installation.
    echo 'TreeMCP needs OpenSSL to verify the release signature.' >&2
    echo "System package command: ${install[*]}" >&2
    if [[ ! -t 2 ]] || ! ( : </dev/tty ) 2>/dev/null; then
        echo 'No interactive terminal. Install OpenSSL first, then rerun the installer.' >&2
        return 1
    fi
    if ! IFS= read -r -p 'Install OpenSSL now? [y/N] ' answer </dev/tty ||
        [[ $answer != [yY] && $answer != [yY][eE][sS] ]]; then
        echo 'OpenSSL installation declined. TreeMCP was not installed.' >&2
        return 1
    fi
    "${install[@]}" </dev/tty || return 1
    if ! command -v openssl >/dev/null; then
        echo 'OpenSSL is still unavailable. TreeMCP was not installed.' >&2
        return 1
    fi
}

verify_manifest() {
    local dir=$1
    # The certificate pins the public key. It is never fetched from the release.
    openssl x509 -pubkey -noout > "$dir/release.pub" <<'CERT' || return 1
-----BEGIN CERTIFICATE-----
MIID/zCCAmegAwIBAgIQQcSKp5wdSIFHfG1k0iNvTTANBgkqhkiG9w0BAQsFADAiMSAwHgYDVQQD
DBdUcmVlTUNQIFJlbGVhc2UgU2lnbmluZzAeFw0yNjEyMTkxODEzMDBaFw0zNjEyMTkxODIzMDBa
MCIxIDAeBgNVBAMMF1RyZWVNQ1AgUmVsZWFzZSBTaWduaW5nMIIBojANBgkqhkiG9w0BAQEFAAOC
AY8AMIIBigKCAYEAo7ToZzSZIY3NwXIJEzGx5Y4pY1YrpBtj9L3WXw7CroK3sgNi/BhJCqdWTuCs
5RrivDHTIGHbTTjafdhOgjEQnxavqZutnEgFLBeaLZPljtEhRxG6dCukx0mv2duCYrYvfqYe70F4
lvHEiwLzxMpuK3YYJQ2lw7al33hDbaok/+mq3IwErFDS98WC+3MQabPBvN1jYWwYd35CDzqg5a6R
VvEST3PtTEUDf6f0etHpS7fJ3VTCFd1XzNMHuixFUEolwAiNne8iPd5Hfi24ucJiyQImAtuiOIov
KhosTQoiby8eOj8JJbC+LWPMifoJMeNyU12O4WPpvdPgv+nymYegTH6UwYztZsDnpSeHVIxk5dWx
/MC6vBZT8jpHmUl70fXkkfWXgtJTnhCG2d1yHuP3Z+Sbp+0XlOCcuSxjJzlmYPzcqxIDEJxfYxCY
TrOPvxa0aPeMTpF+c8bvDupWwSNbVb1DD1YQPYRdAu9iVDN0JQXhO4pgY2QGlbZxbYexCITdAgMB
AAGjMTAvMA4GA1UdDwEB/wQEAwIHgDAdBgNVHQ4EFgQU0Pb1Wuf1q/WHpQYpVegGHOE0poQwDQYJ
KoZIhvcNAQELBQADggGBAAi/lZDZjFZ1cJLfvAqkE1gZyCxrdXUTNmmD+7KPUYcsDI2QTwhbWt5U
SWNkSHjY8Krbc1QuGpP1K+lNuQzdO89qruxNcGCPiGnrMJZkcQL72CjtfZEef6031d69bVOElO9/
65cpW9kclXP7dHSd2yaqSHOjIAG9Hp6iHkfsxn9EOvPa+Q7lgDowKF7TmN9C4OGg7e9U5Pwgvwei
sPWBYiUjcGH3EVTn74UEKizpy/3p41B+WJjOs0MeVLtOke2mDknINl4ic7HaJC4uhbD4N9PodV/c
3OT9hEPDUWf6xjQXfYlNefGY5XASdlWpPEMBu6nK7TlIp7VGsRT4xUTgsNvxwdUeTqPVMAWJj5xI
fP4givaHDdFi6HcGvY3LFD2KNX8DS8tFeUG4M+9uZg/o4606M/MPhNY6/kPkgxDaZoZYU6LWewh7
fkh0Ruj61oRLtu8pXhJ1Ps5TTZhrWLOWrNIYNMG0ODyoJmNd13xVcRcyk8KiGVZH4FEGBgfJ4CsP
Jw==
-----END CERTIFICATE-----
CERT
    # Require the exact RSA-3072 signature size, including on OpenSSL releases
    # which accept a valid signature followed by trailing bytes.
    if [[ $(wc -c < "$dir/SHA256SUMS.sig") != 384 ]] ||
        ! openssl dgst -sha256 -verify "$dir/release.pub" -signature "$dir/SHA256SUMS.sig" "$dir/SHA256SUMS"; then
        echo 'TreeMCP manifest signature verification failed.' >&2
        return 1
    fi
}

install_treemcp() {
    if [[ $(uname -s) != Linux || $(uname -m) != x86_64 || ! -x /lib64/ld-linux-x86-64.so.2 ]]; then
        echo 'The TreeMCP Linux release requires x86-64 Linux with glibc.' >&2
        return 1
    fi

    ensure_openssl

    local data_home=${XDG_DATA_HOME:-}
    [[ $data_home == /* ]] || data_home="$HOME/.local/share"
    local root="$data_home/treemcp"
    local bin="$HOME/.local/bin" tag='v1.1.0'
    local assets="https://github.com/sigdev2/treemcp/releases/download/$tag"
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
    curl -q -fsSL --proto '=https' --retry 3 "$assets/SHA256SUMS" -o "$stage/SHA256SUMS"
    curl -q -fsSL --proto '=https' --retry 3 "$assets/SHA256SUMS.sig" -o "$stage/SHA256SUMS.sig"
    verify_manifest "$stage"
    pattern='^([0-9a-f]{64})  (treemcp-([0-9]+\.[0-9]+\.[0-9]+)-Linux)\.tar\.gz$'
    while IFS= read -r line; do
        if [[ $line =~ $pattern ]]; then
            if [[ -n $digest ]]; then echo 'Ambiguous Linux release manifest.' >&2; return 1; fi
            digest=${BASH_REMATCH[1]} package=${BASH_REMATCH[2]} version=${BASH_REMATCH[3]}
        fi
    done < "$stage/SHA256SUMS"
    if [[ -z $digest ]]; then echo 'Linux archive missing from release manifest.' >&2; return 1; fi
    if [[ v$version != "$tag" ]]; then echo 'Linux archive does not match the release tag.' >&2; return 1; fi

    target="$root/$package"
    curl -q -fsSL --proto '=https' --retry 3 "$assets/$package.tar.gz" -o "$stage/archive"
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
