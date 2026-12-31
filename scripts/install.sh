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
        # Keep old SKILL.md files outside the skill discovery directory.
        backup=$(mktemp -d -- "${dir%/*}/.structural-search.backup.XXXXXXXX") || return 1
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

# Read only TreeMCP's small, flat YAML header. Never execute skill contents
# or mistake a version in a Markdown example for the release.
skill_version() {
    local file=$1 line name=no description=no value='' count=0 legacy=no stamp
    local LC_ALL=C body=''
    local pattern="^version:[[:blank:]]+([\"']?)([0-9]{1,9}\\.[0-9]{1,9}\\.[0-9]{1,9})\\1[[:blank:]]*$"
    [[ -f $file && ! -L $file ]] || return 1
    # A successful read found a NUL or exceeded the 1 MiB file limit.
    if IFS= read -r -d '' -n 1048577 body < "$file"; then
        return 1
    fi
    while IFS= read -r -n 4096 line; do
        line=${line%$'\r'}
        (( ++count <= 32 && ${#line} < 4096 )) || return 1
        if (( count == 1 )); then
            [[ $line == --- ]] || return 1
        elif [[ $line == --- ]]; then
            # Older managed installs have a stamp instead of a header version.
            # Require the exact shipped header as well as the original stamp.
            if [[ $count == 4 && $name == yes && $legacy == yes ]]; then
                stamp="${file%/*}/.treemcp-version"
                [[ -f $stamp && ! -L $stamp && $(wc -c < "$stamp") == 6 ]] || return 1
                diff -q -- "$stamp" <(printf '1.0.0\n') >/dev/null || return 1
                value=1.0.0
            fi
            [[ $name == yes && $description == yes && -n $value ]] || return 1
            printf '%s\n' "$value"
            return 0
        elif [[ $line == 'name: structural-search' && $name == no ]]; then
            name=yes
        elif [[ $line == 'description: '*TreeMCP* && $description == no ]]; then
            description=yes
            if [[ $count == 3 && $line == 'description: Find declarations, calls and other syntax patterns with TreeMCP when searching source files by their code structure.' ]]; then
                legacy=yes
            fi
        elif [[ $line == version:* ]]; then
            [[ -z $value && $line =~ $pattern ]] || return 1
            value=${BASH_REMATCH[2]}
        elif [[ $line =~ ^[[:blank:]]*[\"\']?(name|description|version)[\"\']?[[:blank:]]*: ]]; then
            return 1
        fi
    done <<< "$body"
    return 1
}

install_opencode_skill() (
    local source="$1/share/doc/treemcp/integrations/opencode-v2/.opencode/skills/structural-search"
    local version=$2 config=${XDG_CONFIG_HOME:-} dir base dest choice i old action
    local -a roots=() options=() actions=() updates=()
    if [[ $(skill_version "$source/SKILL.md") != "$version" || ! -f $source/references/cli-call.md ||
        ! -f $source/references/requests.md || ! -f $source/references/workflows.md ]]; then
        echo "Incomplete or mismatched packaged skill for TreeMCP $version." >&2
        return 1
    fi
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
        # Offer the account location even on a new machine. Create it only on selection.
        [[ -d $base || ( $base == "$config/opencode" && ! -e $base && ! -L $base ) ]] || continue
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
            if ! old=$(skill_version "$dest/SKILL.md"); then
                echo "Keeping unrecognized structural-search skill in $dir"
                continue
            fi
            if [[ $old != "$version" ]] && ! printf '%s\n' "$old" "$version" | sort -VC; then
                echo "Keeping newer TreeMCP skill $old at $dest"
                continue
            fi
            if diff -qr --no-dereference -- "$source" "$dest" >/dev/null; then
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
    # Read choices from the terminal, never from a piped script.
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
                publish_opencode_skill "$source" "${options[i]}" yes "$version" || return 1
            done
            return 0
        fi
        for i in "${!options[@]}"; do
            if [[ $choice == "$((i + 1))" ]]; then
                publish_opencode_skill "$source" "${options[i]}" "${actions[i]:+yes}" "$version"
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
    if ! "${install[@]}" </dev/tty; then
        echo 'OpenSSL installation failed. Install it manually, then rerun the installer.' >&2
        return 1
    fi
    if ! command -v openssl >/dev/null; then
        echo 'OpenSSL is still unavailable. TreeMCP was not installed.' >&2
        return 1
    fi
}

verify_manifest() {
    local dir=$1 key=$2
    # The certificate pins the public key. It is never fetched from the release.
    openssl x509 -pubkey -noout > "$key" <<'CERT' || return 1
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
        ! openssl dgst -sha256 -verify "$key" -signature "$dir/SHA256SUMS.sig" "$dir/SHA256SUMS"; then
        echo 'TreeMCP manifest signature verification failed.' >&2
        return 1
    fi
}

# Verify local files in place, or download to a private staging directory.
check_release() {
    local dir=$1 key=$2 tag=$3 assets=${4:-} line pattern
    echo "Checking the signed TreeMCP $tag release manifest..."
    if [[ -n $assets ]]; then
        curl -q -fsSL --proto '=https' --retry 3 "$assets/SHA256SUMS" -o "$dir/SHA256SUMS"
        curl -q -fsSL --proto '=https' --retry 3 "$assets/SHA256SUMS.sig" -o "$dir/SHA256SUMS.sig"
    fi
    verify_manifest "$dir" "$key"
    pattern='^([0-9a-f]{64})  (treemcp-([0-9]+\.[0-9]+\.[0-9]+)-Linux)\.tar\.gz$'
    # Return the authenticated version, basename and digest to install_treemcp.
    digest=''
    while IFS= read -r line || [[ -n $line ]]; do
        if [[ $line =~ $pattern ]]; then
            if [[ -n $digest ]]; then echo 'Ambiguous Linux release manifest.' >&2; return 1; fi
            digest=${BASH_REMATCH[1]} package=${BASH_REMATCH[2]} version=${BASH_REMATCH[3]}
        fi
    done < "$dir/SHA256SUMS"
    if [[ -z $digest ]]; then echo 'Linux archive missing from release manifest.' >&2; return 1; fi
    if [[ v$version != "$tag" ]]; then echo 'Linux archive does not match the release tag.' >&2; return 1; fi
    if [[ -n $assets ]]; then
        echo "Downloading $package.tar.gz..."
        curl -q -fsSL --proto '=https' --retry 3 "$assets/$package.tar.gz" -o "$dir/$package.tar.gz"
    fi
    if ! (cd "$dir" && printf '%s  %s.tar.gz\n' "$digest" "$package" | sha256sum --check --status); then
        echo "$package.tar.gz missing or failed SHA-256 verification." >&2
        return 1
    fi
    echo "Verified signature and SHA-256 for $package.tar.gz"
}

install_treemcp() {
    local repair=no skip_skill=no verify_only=no tool option tag='v2.0.0'
    local digest package version
    for option in "$@"; do
        case $option in
            --repair) repair=yes ;;
            --skip-skill) skip_skill=yes ;;
            --verify-only) verify_only=yes ;;
            --help|-h)
                echo 'Usage: bash install.sh [--repair] [--skip-skill]'
                echo '       bash install.sh --verify-only'
                echo 'Install or update TreeMCP for this account. Rerun to verify the installed files.'
                echo '  --repair      Back up a damaged release and restore it from the verified archive.'
                echo '  --skip-skill  Leave OpenCode skills unchanged without prompting.'
                echo '  --verify-only Check the manifest signature and Linux archive in the current directory, then exit.'
                return 0 ;;
            *) echo "Unknown option: $option. Run bash install.sh --help." >&2; return 2 ;;
        esac
    done
    if [[ $verify_only == yes ]]; then
        if (( $# != 1 )); then echo 'Use --verify-only on its own.' >&2; return 2; fi
        if ! command -v openssl >/dev/null; then
            echo 'Install OpenSSL before using --verify-only.' >&2
            return 1
        fi
        stage=$(mktemp -d)
        trap 'rm -rf -- "$stage"' EXIT
        check_release "$PWD" "$stage/release.pub" "$tag"
        return
    fi
    for tool in uname getconf curl tar gzip sha256sum diff flock mktemp mkdir mv ln readlink grep cp rm wc sort; do
        if ! command -v "$tool" >/dev/null; then
            echo "Missing command: $tool. Install it and rerun the installer." >&2
            return 1
        fi
    done
    if [[ $(uname -s) != Linux || $(uname -m) != x86_64 || ! -x /lib64/ld-linux-x86-64.so.2 ]]; then
        echo 'The TreeMCP Linux release requires x86-64 Linux with glibc.' >&2
        return 1
    fi
    if [[ ! $(getconf GNU_LIBC_VERSION) =~ ^glibc\ ([0-9]+)\.([0-9]+) ]] ||
        (( BASH_REMATCH[1] < 2 || (BASH_REMATCH[1] == 2 && BASH_REMATCH[2] < 35) )); then
        echo 'TreeMCP requires glibc 2.35 or newer.' >&2
        return 1
    fi
    if [[ ${HOME:-} != /* ]]; then echo 'Set HOME to an absolute path.' >&2; return 1; fi

    local data_home=${XDG_DATA_HOME:-}
    [[ $data_home == /* ]] || data_home="$HOME/.local/share"
    local root="$data_home/treemcp"
    local bin="$HOME/.local/bin"
    local assets="https://github.com/sigdev2/treemcp/releases/download/$tag"
    local target active='' backup=''
    mkdir -p -- "$root" "$bin"
    exec 9>>"$root/.install.lock"
    if ! flock -xn 9; then echo 'Another TreeMCP installer is running. Try again later.' >&2; return 1; fi

    # Refuse to replace a command from a different installation.
    if [[ -L "$bin/treemcp" ]]; then
        active=$(readlink -- "$bin/treemcp")
        local previous=${active%/bin/treemcp}
        if [[ $active != "$previous/bin/treemcp" || ${previous%/*} != "$root" ||
            ! ${previous##*/} =~ ^treemcp-[0-9]+\.[0-9]+\.[0-9]+-Linux$ || -L $previous ||
            ( ! -f $previous/.archive-sha256 && $previous != "$root/treemcp-${tag#v}-Linux" ) ]]; then
            echo "Existing $bin/treemcp belongs to another installation." >&2
            return 1
        fi
        local current=${previous##*/treemcp-}
        current=${current%-Linux}
        if ! printf '%s\n' "$current" "${tag#v}" | sort -VC; then
            echo "A newer TreeMCP $current is active. Use its installer or a later release." >&2
            return 1
        fi
    elif [[ -e "$bin/treemcp" ]]; then
        echo "Existing $bin/treemcp belongs to another installation." >&2
        return 1
    fi

    ensure_openssl
    stage=$(mktemp -d -- "$root/.install.XXXXXXXX")
    trap 'rm -rf -- "$stage"' EXIT
    check_release "$stage" "$stage/release.pub" "$tag" "$assets"
    target="$root/$package"
    # Even as container root, never restore the build machine's UID or GID.
    tar --no-same-owner --no-same-permissions -xzf "$stage/$package.tar.gz" -C "$stage"
    printf '%s\n' "$digest" > "$stage/$package/.archive-sha256"
    if [[ -L $target || ( -e $target && ! -d $target ) ]]; then
        echo "Unexpected contents at $target. Cannot replace this path." >&2
        return 1
    fi
    if [[ -d $target ]] && diff -qr --no-dereference -- "$stage/$package" "$target" &&
        [[ -x $target/bin/treemcp ]]; then
        "$target/bin/treemcp" --self-check
    else
        if [[ -d $target && $active != "$target/bin/treemcp" &&
            ( ! -f $target/.archive-sha256 || -L $target/.archive-sha256 ) ]]; then
            echo "Unexpected contents at $target. Cannot replace an unmanaged directory." >&2
            return 1
        fi
        if [[ -d $target && $repair != yes ]]; then
            echo "Unexpected contents at $target. Stop clients and rerun with --repair to back up and restore this version." >&2
            return 1
        fi
        "$stage/$package/bin/treemcp" --self-check
        if [[ -d $target ]]; then
            backup=$(mktemp -d -- "$root/.$package.backup.XXXXXXXX")
            mv -T -- "$target" "$backup"
            echo "Saved previous release at $backup"
        fi
        if ! mv -Tn -- "$stage/$package" "$target" || [[ -d $stage/$package ]]; then
            if [[ -n $backup ]]; then mv -Tn -- "$backup" "$target"; fi
            echo "Could not activate $package." >&2
            return 1
        fi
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
    if [[ :$PATH: != *":$bin:"* ]]; then echo 'For this shell run: export PATH="$HOME/.local/bin:$PATH"'; fi
    echo "User guide: $target/share/doc/treemcp/docs/user/README.md"

    if [[ $skip_skill == yes ]]; then return 0; fi
    install_opencode_skill "$target" "$version" >&2 ||
        echo 'Could not install the optional OpenCode skill.' >&2
}

install_treemcp "$@"
