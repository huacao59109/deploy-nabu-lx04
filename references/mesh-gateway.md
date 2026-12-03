# 修复 SP5.5 的蓝牙 Mesh 网关

典型症状是手机小爱音箱 App 可以打开 LX04 主页，但开启「蓝牙 Mesh 网关」后提示“开启超时，请重试”。已验证的 SP5.5 组合中，小米桌面查询初始化结果时，内置 0038 网关返回了配网状态。与桌面匹配的 0039 可以作为普通系统应用更新安装。网关包名是 `com.xiaomi.mesh.gateway`，与音箱上停用的米家界面 `com.xiaomi.smarthome` 分开。

## 检查与安装

从 skill 根目录执行。完整部署时沿用已选定的 ADB 序列号 `$serial`。单独修复时先按[两版共用的安装与登录](deployment.md#两版共用的安装与登录)准备 ADB 并授权电脑，再在 PowerShell 选择目标：

```powershell
adb devices -l
$serial = Read-Host '请输入列表中状态为 device 的目标 LX04 完整序列号'
```

如果只连着一台已授权的 LX04，下文的 `check` 和 `apply` 都可省略整个 `--serial $serial` 参数。

```powershell
python scripts/repair_mesh.py check --serial $serial
```

| 检查结果 | 接下来的操作 |
|---|---|
| `REPAIR_AVAILABLE` | 桌面和系统内置网关的 SHA-256 匹配已验证组合。执行下面的更新。 |
| `ALREADY_FIXED` | 当前活动 APK 已是已验证的 0039，跳过下载和安装。 |
| `NOT_APPLICABLE` | 记录具体原因，保留当前版本和用户的停用设置。其他 ROM 或更新版本需分别判断。 |

ADB 离线、未授权或读取失败时，先恢复到同一目标的连接，再运行检查。下面两行只在 `REPAIR_AVAILABLE` 时执行：

```powershell
$meshApk = python scripts/fetch_mesh.py
if ($LASTEXITCODE -ne 0) { throw '未取得已校验的 0039 网关组件' }
python scripts/repair_mesh.py apply --serial $serial --apk "$meshApk"
if ($LASTEXITCODE -ne 0) { throw '网关更新尚未验证，请检查输出并重新运行 check' }
```

下载器按需从 SP6 存档读取包含网关的字节范围，校验 APK 的 SHA-256 后写入本地缓存。离线时可用 `python scripts/fetch_mesh.py --apk "<本机的 MeshGateway.apk>"` 导入已有文件。已装 SP5.5 的音箱只更新网关组件，全程使用已授权的 ADB。修复无需 Nabu 账户、模型 Key、HA 或刷机工具。

## 验收

1. 需要启用网关时，请用户在手机小爱音箱 App 选择这台 LX04，打开「蓝牙 Mesh 网关」，等待初始化，退出页面再进入，确认开关仍显示开启。用户希望保持关闭时，记录组件检查结果即可。
2. 有已绑定的 Mesh 灯时，手机关闭蓝牙并切到移动网络，在米家改变一次亮度，观察灯的实际变化。家里有其他网关时，只有 LX04 的同次转发记录或隔离其他网关的独立测试才能确认由 LX04 执行。分别记录组件版本、开关状态和实际控制结果。
3. 随部署重启的音箱，在最终验收时复查活动 APK 及用户选择的开关状态。检查日志时只记录结果，可搜索 `onMeshInitDone result: 0`。在已验证机型上，单看网关进程运行不足以判断初始化成功。

原版 0038 保留在系统分区。确需回退时，在系统应用详情选择该网关的「卸载更新」，事先告知用户可能需要重新开启或配置网关。回退后运行同一条 `check` 核对版本。
