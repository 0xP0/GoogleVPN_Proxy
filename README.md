# GOST 局域网共享代理

在 Android 手机的 Termux 中运行 GOST，向局域网设备提供 SOCKS5 和 HTTP 代理。适用于 Pixel 等 ARM64 手机；当手机 VPN 接管 Termux 流量时，其他设备可以通过代理使用该 VPN 出口。

## 环境要求

- Android ARM64（`uname -m` 为 `aarch64` 或 `arm64`）。
- 安装使用 apt 包管理器的 [Termux](https://github.com/termux/termux-app/releases)，无需 root。
- 手机能访问 GitHub API、官方 Releases 及其下载域名。
- 客户端与手机处于能够互访的局域网，客户端支持 SOCKS5 或 HTTP 代理。

## 安装

在 Termux 执行下面整段命令，先完整升级 Termux 软件包，再将脚本保存到固定目录并安装：

```bash
apt update &&
apt full-upgrade -y &&
apt install -y curl &&
curl --version &&
mkdir -p "$HOME/google-vpn-proxy" &&
cd "$HOME/google-vpn-proxy" &&
curl -fL --retry 2 --proto '=https' --proto-redir '=https' \
  https://raw.githubusercontent.com/0xP0/GoogleVPN_Proxy/main/gv.sh -o gv.sh.new &&
mv gv.sh.new gv.sh &&
bash gv.sh install
```

首次安装时设置两个不同的端口（1024–65535），直接回车则随机选择。安装完成后立即启动代理，并配置 Termux 登录 shell 自动启动。请保留安装目录及其中的 `gv.sh`，自动启动使用该脚本的绝对路径。

Termux 使用滚动更新，不支持只升级部分软件包。安装和升级脚本也会先执行完整的软件包升级；若升级失败，立即停止，不继续下载或替换 GOST。软件包管理器若询问配置文件处理方式，请根据屏幕提示选择并完成升级。

如果已经克隆本仓库，在仓库目录执行 `bash gv.sh install` 即可。运行文件和配置均保存在脚本所在目录，与启动时的工作目录无关。不要使用 `bash <(curl ...)` 安装。

## 官方版本与升级

脚本通过 [GOST 官方仓库](https://github.com/go-gost/gost) 的 [最新稳定版接口](https://api.github.com/repos/go-gost/gost/releases/latest) 获取版本，下载对应的 `gost_<版本>_android_arm64.tar.gz`，并使用同次发布的 `checksums.txt` 校验 SHA256。

- 仅接受 v3 正式版本；如果最新版本跨越主版本或缺少 Android ARM64 包，停止更新，等待兼容性适配。
- 下载、校验或执行版本检查失败时，不替换已有 GOST。
- 安装和升级均保留已有 `config.yaml`。新版通过检查后，短暂停止代理并替换程序；旧程序保存在 `gost.previous`。
- 新版启动后检查后台会话是否存活；失败则恢复旧程序，原先正在运行的代理会尝试重新启动。此检查不代表 VPN、DNS 和代理端到端连通性已验证。
- 每次升级都会重新下载官方包，即使版本相同。仓库内历史 `gost_3.0.0_linux_arm64.tar.gz` 不再参与安装。
- 不再使用第三方下载中转，不跳过 TLS 证书验证，也不会在打开菜单时覆盖脚本自身。

```bash
cd "$HOME/google-vpn-proxy"
bash gv.sh upgrade
```

上面的命令升级 GOST 程序；更新 `gv.sh` 本身可重新执行安装命令，已有配置会保留。Git 克隆用户可拉取仓库更新后执行 `bash gv.sh upgrade`。

## 日常使用

进入安装目录后运行 `bash gv.sh` 打开菜单，也可以直接使用命令：

| 命令 | 功能 |
| --- | --- |
| `bash gv.sh install` | 安装官方最新版，已有配置会保留 |
| `bash gv.sh upgrade` | 升级官方最新版并启动代理 |
| `bash gv.sh start` | 启动代理，已运行时不重复启动 |
| `bash gv.sh stop` | 停止本项目的代理 |
| `bash gv.sh restart` | 重启代理，应用修改后的配置 |
| `bash gv.sh status` | 查看版本、运行状态和端口 |
| `bash gv.sh uninstall` | 删除程序、配置、日志和本项目自动启动配置 |

在手机 Wi-Fi 设置中查看局域网 IP，并在客户端填写该 IP、对应端口及代理类型。配置位于 `config.yaml`，日志位于 `gost.log`。修改端口前先停止代理，编辑配置后再启动。

退出菜单、输入 `exit` 退出 shell，或将 Termux 切到后台，都不会主动停止代理；请使用 `bash gv.sh stop`。下一次进入登录 shell 时会再次自动启动。Android 强制停止应用或后台进程回收仍可能中断代理；可按需调整 Termux 的电池优化设置。

默认代理监听所有网络接口且没有账号密码，请在可信局域网使用。手机 VPN 必须允许 Termux 流量通过；脚本本身不负责连接或开通 Google VPN。

## 从旧版脚本迁移

旧版使用 `$PREFIX/etc/profile.d/gost.sh` 自动启动，且操作通用的 `myscreen` 会话。新版检测到该旧启动脚本时会停止安装，避免两个代理争用端口。

先确认 `myscreen` 是旧版代理会话（可用 `screen -ls` 查看），在 Termux 手动停用：

```bash
screen -S myscreen -X quit
mv "$PREFIX/etc/profile.d/gost.sh" "$PREFIX/etc/profile.d/gost.sh.disabled"
```

仅对本项目旧版创建的文件和会话执行以上操作。然后在原安装目录更新 `gv.sh` 并运行 `bash gv.sh install`，即可保留原来的 `config.yaml`；也可以将配置复制到新的安装目录后再安装。新版使用独立的 `gv-gost` 会话，不会终止其他 Detached 会话。

## curl 无法启动时的修复

如果出现 `CANNOT LINK EXECUTABLE "curl"` 或缺少 `SSL_set_quic_tls_early_data_enabled` 等符号，通常是新版 libcurl 与旧版 OpenSSL 等依赖混用。不要仅重装 curl；`pkg` 也依赖 curl，请直接运行：

```bash
apt update && apt full-upgrade -y && curl --version
```

确认能正常显示 curl 版本后，重新执行上面的安装命令。如果 apt 自身报错，请先处理完整的 apt 错误，不要删除 Termux 数据或手动删除动态库。[Termux 官方依赖问题说明](https://github.com/termux/termux-packages/wiki/Termux-execution-environment#package-dependencies-are-outdated)

## 本地检查

```bash
bash -n gv.sh
shellcheck gv.sh
python3 -m unittest discover -s tests -v
```

测试使用本地模拟的发布包和后台会话，覆盖下载失败、SHA256 不匹配、升级及回滚等路径；实际代理连接仍需在 Android 真机验证。

--------------------------------------------------
### 教程：

#### 相关说明及注意点请查看[甬哥博客说明与google-pixel-VPN视频教程](https://ygkkk.blogspot.com/2025/02/pixelgooglevpn.html)

Google pixel手机及VPN使用心得[视频教程系列](https://www.youtube.com/playlist?list=PLMgly2AulGG_wlFVKqKmr6_8RQYG5UgI6)

[最新！永久免费的Google VPN教程（五）：解决前置代理引导Google VPN报错问题，一键脚本支持socks+http共享Google VPN到局域网](https://youtu.be/Wt7c-4pnLCg)

-----------------------------------------------------
### 交流平台：[甬哥博客地址](https://ygkkk.blogspot.com)、[甬哥YouTube频道](https://www.youtube.com/@ygkkk)、[甬哥TG电报群组](https://t.me/+jZHc6-A-1QQ5ZGVl)、[甬哥TG电报频道](https://t.me/+DkC9ZZUgEFQzMTZl)

--------------------------------------------------------
### 感谢支持！微信打赏甬哥侃侃侃ygkkk
![41440820a366deeb8109db5610313a1](https://github.com/user-attachments/assets/551cc2e1-a55a-444b-9c9c-2419ee5f14df)

--------------------------------------------------------

### 感谢你右上角的star🌟
[![Stargazers over time](https://starchart.cc/yonggekkk/google_vpn_proxy.svg)](https://starchart.cc/yonggekkk/google_vpn_proxy)

---------------------------------------
#### 声明：所有代码来源于Github社区与ChatGPT的整合，[gost](https://github.com/go-gost/gost/releases)、[Termux](https://github.com/termux/termux-app/releases)
