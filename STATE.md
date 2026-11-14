---
name: kindle-today-app-state
description: Kindle「今日毕」应用——全功能交付态：三源待办+习惯打卡+屏保联动+手机端+体检，唯微软源待 Azure client_id
metadata:
  type: project
---

# Kindle「今日毕」应用实施进度

**计划**：工作区 kindle-today-plan.md · **Mac 中枢**：/Users/a1-6/kindle-today/（README 运维手册 · check.py 一键体检 14 项）
**App ID**：com.kindle.today · 显示名「今日毕」（今日事今日毕）· 启动书《今日毕》在图书馆 · 手机端 http://192.168.15.201:18867/add.html（同 Wi-Fi）
**仓库**：https://github.com/cpufreestyle/kindle-today（private）· tokens.json 已 gitignore

## 已交付（2026-11-08/09，全部实测）

- **三源待办**：苹果 Reminders（osascript，TCC 双授权）✅ / 谷歌 Tasks（OAuth 已通，HTTP 层带断读恢复+网络抖动自动重试）✅ / 三星（无 API → 手机 /add.html 快捷捕获+删除）✅；微软等 Azure client_id（device code 流程就绪）
- **UI**：chromebar 原生顶栏（kwordle 的 configureChrome API）+ 统计卡 + 实心黑圈白勾完成态 + streak 徽章 + 空状态 + user-select:none；到期日人话（今天/明天/周X/⚠过期）+ 过期>有期>无期排序
- **屏保联动**：/ss-today.png（Pillow 1072×1448，内容只在数据变化时变）→ fetchloop md5 守卫拉取 → bg_ss01.png 进屏保池（与监控仪表 bg_ss00 随机轮显）；习惯 ☑/□ 实态经 fetchloop 读 localStorage db → POST /habitstate 回流
- **运维**：check.py 14 项体检（dev_cmd 教训：管道 printf|nc 会被 stdin-EOF 立即断连，必须 sleep 保活；telnetd IAC 协商期命令会丢，sleep 2 先行）；fetchloop v2 含每日 localStorage db 备份（today-backup/ 留 3 份）
- **手机端**：/add.html 记待办+删待办+增删习惯；manual.txt 为手动源存储（source S）
- **电子屏设计铁律**：无灰填充/2px 黑线/实心黑圈=完成/形态不靠灰度

## 待办

1. 微软源：等用户 Azure 注册（分流规则 6 条已给，小火箭/手动加）
2. 用户日常验收（点击/勾选/屏保实际显示效果）
3. 沙箱名实测再确认（com.kindle 共享沙箱，fetchloop LSDB 已按此配置）

## 关键坑位（全记录）

- 浏览器/系统代理 127.0.0.1:1082 劫持本机 HTTP 与 localhost 跳转（谷歌 OAuth 回调 ERR_CONNECTION_REFUSED 同源）——urllib 一律 ProxyHandler({})；授权码手动换
- 国内 DNS 污染：谷歌域名解析出假私网 IP → DNS 私网防护误拦，SSRF 边界改为纯白名单
- 授权码一次性：IncompleteRead 时 550 字节已含成功响应但读取崩 = 已消费，需重新授权
- png/footer 含时间戳会让 md5 每 30s 变化触发推屏——屏保图内容只随数据变
