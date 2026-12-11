#!/usr/bin/env bash
# GOST official-release installer for Termux (Android ARM64).
set -euo pipefail

INSTALL_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SESSION_NAME="gv-gost"
RELEASE_API="https://api.github.com/repos/go-gost/gost/releases/latest"
WORK_DIR=""

cleanup() {
    if [[ -n "$WORK_DIR" && -d "$WORK_DIR" ]]; then
        rm -rf -- "$WORK_DIR"
    fi
}

download() {
    curl --fail --location --show-error --silent --retry 2 \
        --connect-timeout 15 --max-time 300 --proto '=https' --proto-redir '=https' \
        "$1" --output "$2"
}

require_termux() {
    if [[ "${PREFIX:-}" != /data/data/com.termux/files/usr ]] || ! command -v apt >/dev/null; then
        echo "请在使用 apt 包管理器的 Android Termux 中运行此脚本。" >&2
        return 1
    fi
    case "$(uname -m)" in
        aarch64|arm64) ;;
        *) echo "目前仅支持 Android ARM64。" >&2; return 1 ;;
    esac
}

install_dependencies() {
    # Termux does not support partial upgrades. pkg itself needs a working curl.
    apt update
    apt full-upgrade -y
    apt install -y curl jq tar coreutils screen
    curl --version >/dev/null
}

is_running() {
    command -v screen >/dev/null && screen -S "$SESSION_NAME" -Q select . >/dev/null 2>&1
}

start_proxy() {
    if is_running; then
        echo "代理已在运行。"
        return 0
    fi
    if [[ ! -x "$INSTALL_DIR/gost" || ! -f "$INSTALL_DIR/config.yaml" ]]; then
        echo "请先安装 GOST 并生成配置。" >&2
        return 1
    fi
    # Arguments are expanded by the child shell, not this shell.
    # shellcheck disable=SC2016
    screen -dmS "$SESSION_NAME" bash -c 'exec "$1" -C "$2" >>"$3" 2>&1' _ \
        "$INSTALL_DIR/gost" "$INSTALL_DIR/config.yaml" "$INSTALL_DIR/gost.log" || return 1
    sleep 2
    if ! is_running; then
        echo "启动失败，请查看 $INSTALL_DIR/gost.log" >&2
        return 1
    fi
    echo "代理已启动。"
}

stop_proxy() {
    if is_running; then
        screen -S "$SESSION_NAME" -X quit || return 1
        sleep 1
        if is_running; then
            echo "代理尚未停止，请稍后重试。" >&2
            return 1
        fi
    fi
}

read_port() {
    local label="$1" excluded="${2:-}" value
    while true; do
        read -r -p "设置 $label 端口（回车随机选择 10000–65535）：" value || return 1
        if [[ -z "$value" ]]; then
            value=$(shuf -i 10000-65535 -n 1)
        fi
        if [[ "$value" =~ ^[0-9]{1,5}$ ]]; then
            value=$((10#$value))
            if (( value >= 1024 && value <= 65535 )) && [[ "$value" != "$excluded" ]]; then
                PORT_RESULT="$value"
                return 0
            fi
        fi
        echo "请输入 1024–65535 的整数，两个代理端口不能相同。"
    done
}

create_config() {
    local socks_port http_port
    if [[ -f "$INSTALL_DIR/config.yaml" ]]; then
        echo "保留现有 config.yaml 和端口设置。"
        return 0
    fi
    read_port SOCKS5
    socks_port="$PORT_RESULT"
    read_port HTTP "$socks_port"
    http_port="$PORT_RESULT"
    cat > "$INSTALL_DIR/config.yaml" <<EOF
services:
  - name: service-socks5
    addr: ":$socks_port"
    resolver: resolver-0
    handler:
      type: socks5
      metadata:
        udp: true
        udpBufferSize: 4096
    listener:
      type: tcp
  - name: service-http
    addr: ":$http_port"
    resolver: resolver-0
    handler:
      type: http
    listener:
      type: tcp
resolvers:
  - name: resolver-0
    nameservers:
      - addr: tls://8.8.8.8:853
        prefer: ipv4
        ttl: 5m0s
        async: true
      - addr: tls://8.8.4.4:853
        prefer: ipv4
        ttl: 5m0s
        async: true
      - addr: tls://[2001:4860:4860::8888]:853
        prefer: ipv6
        ttl: 5m0s
        async: true
      - addr: tls://[2001:4860:4860::8844]:853
        prefer: ipv6
        ttl: 5m0s
        async: true
EOF
}

prepare_release() {
    local tag version asset asset_url checksum_url expected actual
    WORK_DIR=$(mktemp -d "$INSTALL_DIR/.gost-update.XXXXXX")
    echo "正在查询 GOST 官方最新稳定版……"
    download "$RELEASE_API" "$WORK_DIR/release.json"
    tag=$(jq -er 'select(.draft == false and .prerelease == false) | .tag_name' "$WORK_DIR/release.json")
    if [[ ! "$tag" =~ ^v3\.[0-9]+\.[0-9]+$ ]]; then
        echo "不支持的版本：${tag}。仅自动更新 GOST v3 稳定版。" >&2
        return 1
    fi
    version="${tag#v}"
    asset="gost_${version}_android_arm64.tar.gz"
    asset_url=$(jq -er --arg name "$asset" '.assets[] | select(.name == $name) | .browser_download_url' "$WORK_DIR/release.json")
    checksum_url=$(jq -er '.assets[] | select(.name == "checksums.txt") | .browser_download_url' "$WORK_DIR/release.json")
    if [[ "$asset_url" != "https://github.com/go-gost/gost/releases/download/$tag/$asset" || \
          "$checksum_url" != "https://github.com/go-gost/gost/releases/download/$tag/checksums.txt" ]]; then
        echo "官方发布包地址异常，已取消更新。" >&2
        return 1
    fi
    echo "下载 $asset"
    download "$asset_url" "$WORK_DIR/$asset"
    download "$checksum_url" "$WORK_DIR/checksums.txt"
    expected=$(awk -v name="$asset" '$2 == name || $2 == "*" name { print $1 }' "$WORK_DIR/checksums.txt")
    if [[ ! "$expected" =~ ^[[:xdigit:]]{64}$ ]]; then
        echo "未找到唯一有效的 SHA256 校验值，已取消更新。" >&2
        return 1
    fi
    actual=$(sha256sum "$WORK_DIR/$asset")
    if [[ "${actual%% *}" != "$expected" ]]; then
        echo "SHA256 校验失败，已取消更新。" >&2
        return 1
    fi
    tar -xzf "$WORK_DIR/$asset" -C "$WORK_DIR" gost
    chmod +x "$WORK_DIR/gost"
    "$WORK_DIR/gost" -V
}

activate_release() {
    local had_old=0 was_running=0
    if [[ -f "$INSTALL_DIR/gost" ]]; then
        cp -p -- "$INSTALL_DIR/gost" "$INSTALL_DIR/gost.previous"
        had_old=1
    fi
    if is_running; then was_running=1; fi
    stop_proxy
    if ! mv -f -- "$WORK_DIR/gost" "$INSTALL_DIR/gost"; then
        if (( was_running )); then start_proxy || true; fi
        return 1
    fi
    if start_proxy; then
        echo "GOST 更新完成，现有配置已保留。"
        return 0
    fi
    stop_proxy || return 1
    if (( had_old )); then
        cp -p -- "$INSTALL_DIR/gost.previous" "$INSTALL_DIR/gost"
        echo "新版启动失败，已恢复旧版文件。" >&2
        if (( was_running )); then start_proxy || true; fi
    else
        rm -f -- "$INSTALL_DIR/gost"
    fi
    return 1
}

install_autostart() {
    local hook="$PREFIX/etc/profile.d/gv-gost.sh"
    mkdir -p -- "$(dirname -- "$hook")"
    # Absolute paths allow login shells to start from any working directory.
    printf '# GoogleVPN_Proxy autostart\nbash %q start >/dev/null 2>&1\n' \
        "$INSTALL_DIR/gv.sh" > "$hook"
    echo "已启用 Termux 登录 shell 自动启动。"
}

check_legacy_install() {
    local legacy="$PREFIX/etc/profile.d/gost.sh"
    if [[ -f "$legacy" ]] && grep -Fq "./gost -C config.yaml" "$legacy"; then
        echo "检测到旧版启动脚本 ${legacy}。请先按 README 的旧版迁移步骤停用，再安装新版。" >&2
        return 1
    fi
}

install_or_upgrade() {
    check_legacy_install
    install_dependencies
    prepare_release
    create_config
    activate_release
    install_autostart
}

show_status() {
    if [[ -x "$INSTALL_DIR/gost" ]]; then "$INSTALL_DIR/gost" -V; fi
    if is_running; then echo "状态：运行中"; else echo "状态：已停止"; fi
    if [[ -f "$INSTALL_DIR/config.yaml" ]]; then
        awk '/name: service-/ {name=$3} /addr:/ && name != "" {print name, $2; name=""}' "$INSTALL_DIR/config.yaml"
    fi
    echo "日志：$INSTALL_DIR/gost.log"
}

uninstall() {
    stop_proxy
    rm -f -- "$PREFIX/etc/profile.d/gv-gost.sh" \
        "$INSTALL_DIR/gost" "$INSTALL_DIR/gost.previous" "$INSTALL_DIR/config.yaml" "$INSTALL_DIR/gost.log"
    echo "已卸载代理及自动启动配置，保留 gv.sh 和项目文档。"
}

show_menu() {
    local choice
    echo "GOST 局域网共享代理（官方最新稳定版 / Android ARM64）"
    show_status
    printf '\n1. 安装 / 升级（保留配置）\n2. 卸载\n3. 启动\n4. 停止\n5. 查看状态\n0. 退出菜单\n'
    read -r -p "请选择：" choice || return 0
    case "$choice" in
        1) install_or_upgrade ;;
        2) uninstall ;;
        3) start_proxy ;;
        4) stop_proxy ;;
        5) show_status ;;
        0) ;;
        *) echo "无效选项。" >&2; return 1 ;;
    esac
}

main() {
    require_termux
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    case "${1:-menu}" in
        menu) show_menu ;;
        install|upgrade) install_or_upgrade ;;
        start) start_proxy ;;
        stop) stop_proxy ;;
        restart) stop_proxy; start_proxy ;;
        status) show_status ;;
        uninstall) uninstall ;;
        *) echo "用法：bash gv.sh [install|upgrade|start|stop|restart|status|uninstall]" >&2; return 1 ;;
    esac
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
