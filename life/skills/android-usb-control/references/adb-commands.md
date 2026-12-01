# ADB 常用操作

以下为 macOS/Linux 主机 shell 示例.调用 `exec_command` 时使用实际存在的工作目录;若会话旧目录已不存在,可用 `/private/tmp`(macOS)或 `/tmp`,不要把进程启动失败误判为 ADB 故障.

## 连接与选择

```sh
command -v adb
adb version
adb devices -l
```

从实际输出确认目标序列号和 USB 连接后设置专用变量,所有后续命令固定该设备:

```sh
phone_serial='实际观察到的目标序列号'
adb -s "$phone_serial" get-state
```

Shell 变量不保证跨工具调用保留,应在需要时重新设置;自动化代码优先使用参数数组,避免将任意用户文字拼成 shell 命令.单台无歧义 USB 设备可用 `adb -d`.

## 前台与截图

```sh
adb -s "$phone_serial" shell dumpsys activity activities | rg 'mResumedActivity|topResumedActivity'
adb -s "$phone_serial" shell dumpsys window | rg 'mCurrentFocus|mFocusedApp'
phone_tmp_dir=$(mktemp -d /tmp/android-usb.XXXXXX)
adb -s "$phone_serial" exec-out screencap -p > "$phone_tmp_dir/screen.png"
```

用 `view_image` 打开绝对路径截图后再决定动作.`exec-out` 输出原始 PNG 二进制,不通过文本通道传递.需要核对尺寸时可读取 PNG 头:

```sh
python3 - "$phone_tmp_dir/screen.png" <<'PY'
import struct, sys
from pathlib import Path
raw = Path(sys.argv[1]).read_bytes()
if raw[:8] != b'\x89PNG\r\n\x1a\n':
    raise SystemExit('截图不是有效 PNG,停止操作')
print('width,height =', *struct.unpack('>II', raw[16:24]))
PY
```

显示图片若为 `Wd × Hd`,原图为 `W × H`,观察点 `(xd, yd)` 对应:`x = round(xd * W / Wd)`,`y = round(yd * H / Hd)`.例如原图 1260×2800 被缩至 922×2048,需要分别按宽高比例换算.若图片裁剪,旋转或有外边距,不能直接套该比例,应先获取未裁剪截图.

## 点击,滑动与按键

以下数字仅示例,执行前替换为当前截图中观察到的位置:

```sh
adb -s "$phone_serial" shell input tap 500 900
adb -s "$phone_serial" shell input swipe 900 1500 900 800 500
adb -s "$phone_serial" shell input keyevent KEYCODE_BACK
adb -s "$phone_serial" shell input keyevent KEYCODE_HOME
```

滑动参数为起点,终点,持续毫秒.选择避开消息链接,输入框和系统边缘手势的区域;聊天历史一般手指向下拖动显示更早内容,实际方向必须验证.每次状态变化后重新读取前台,截图,不默认固定等待时间就代表加载完成.

已观察并确认正确输入框获得焦点后,简单 ASCII 可用:

```sh
adb -s "$phone_serial" shell input text 'hello'
```

输入后核对显示内容;不要自动追加 Enter,因为 Enter 在聊天页面可能发送消息.

## 停止与清理

截图完成读取后仅删除本任务生成的文件:

```sh
rm -- "$phone_tmp_dir/screen.png"
rmdir -- "$phone_tmp_dir"
```

批量操作应有屏数或时间上限,目标页面检查和停止机制.识别失败,前台改变,出现登录/时限页或无进展时先退出循环.整图哈希会受状态栏时间影响;判断内容是否前进可比较正文 OCR 或内容区域,同时结合页面边界证据.
