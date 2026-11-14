# Kindle「今日毕」— 习惯打卡 + 待办聚合（Mac 中枢）

一屏两区：上半习惯打卡（本地），下半待办聚合（微软/谷歌/苹果三源）。
完整设计见工作区 kindle-today-plan.md；设备端部署见 README 末尾"设备部署"。

## 架构（全部复用已验证组件）

```
微软 Graph / 谷歌 Tasks ──→ sync_cloud.py ──→ /tmp/kindle-todo-cloud.json
苹果 Reminders ──osascript──→ fetch_reminders.sh ──→ /tmp/kindle-reminders.tsv
                                     ↓ 只读文件
                          server.py :18867 ──渲染──→ /todo.html
                                     ↑ POST /done（单条或数组）
Kindle fetchloop（30s）──拉页面──→ mesquite 应用目录 index.html
Kindle localStorage（today_pending）──fetchloop 上报──→ doneq/ ──sync_cloud drain──→ 三源 API
```

- server.py 零外联（Mimosa 规则）：只读采集文件 + 写 doneq 作业文件
- sync_cloud.py：唯一网络层（固定域名白名单 + 私网 IP/DNS 防护 + 禁重定向 + 路径 containment）
- 习惯数据 = WAF localStorage（磁盘后备 /mnt/us/.active_content_sandbox/today/.../file__0.localstorage）

## 文件

| 文件 | 作用 |
|---|---|
| server.py | :18867 渲染 + /done 队列 + /health /debug |
| sync_cloud.py | 三源之外的微软/谷歌采集 + doneq drain（苹果 job 也在这 drain） |
| fetch_reminders.sh | 苹果 Reminders → TSV（osascript，TCC 已授权 dev.zcode.app→Reminders） |
| auth_setup.py | 微软 device code / 谷歌 loopback 一次性授权向导 |
| habits.json | 习惯列表配置（改完即生效，下次渲染带上） |
| tokens.json | OAuth 刷新令牌（0600，auth_setup 生成；MS 令牌自动轮换会回写） |
| device/ | script.js、fetchloop-today.sh、offline.html、bootstrap index.html |
| doneq/ | 勾选作业队列（drain 成功移 done/，失败留下次重试） |

## LaunchAgents（已装载）

- com.kindle.reminders（120s）· com.kindle.today-server（KeepAlive）· com.kindle.todo-cloud（120s）

## 运维三动作（面板同款）

```
curl -s http://127.0.0.1:18867/health          # 体检（apple/cloud 计数 + ts）
curl -s http://127.0.0.1:18867/debug           # 全量数据
launchctl list | grep kindle                   # 三 agent 在位
```

- **习惯列表**：编辑 habits.json，下一次 fetchloop 拉取即生效
- **手动跑一次云同步**：`/usr/bin/python3 /Users/a1-6/kindle-today/sync_cloud.py`
- **微软/谷歌授权**：`/usr/bin/python3 /Users/a1-6/kindle-today/auth_setup.py`（Azure device code / GCP loopback）
- **三星手动导入**：把待办写入 /tmp/kindle-reminders.tsv 同格式（v1 手动）

## 已知事项

- Mimosa 对常量路径拼接的"路径穿越"高危告警为已知误报（写路径均有 containment 校验）
- 苹果 id 的 x-apple-reminder:// scheme 不能用于 AppleScript id 定位语法 → _apple_mark 用 UUID 后缀 whose 匹配
- mesquite localStorage 刷盘时机未实测（WebKit 通常秒级定时刷；最差应用关闭时刷）
