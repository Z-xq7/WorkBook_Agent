# 页页学习小助手接入与学习小纸条合并审查记录（2027-01-01 第九轮）

## 结论
- 已生成分支 `feat/home-pagepage-whisper` 并完成集成；仅改前端代码、前端静态素材与文档，未改后端、数据库迁移与接口。
- 页页与「学习小纸条」已合并为 `.home-whisper` 单组件：保留时段问候、14 秒轮换、“换一句”、收起 / 展开与本地固定文案池；凌晨首条仍精确为“夜猫子，这么晚还不睡是有什么心事吗？”，不接新闻源、不伪造数据。
- 桌面端右下角组合浮层（气泡 + 124×154 立绘）与窄屏正文流内卡片（86×108 立绘）均完成真实页面核对；360° 无横向溢出，无文字截断异常。
- 发现并修复一处收起态布局问题：原 `.home-whisper--closed { width: auto }` 优先级低于 `.student-home .home-whisper`，收起后透明容器仍占 392px 且按钮落在左侧；已补 `.student-home .home-whisper--closed { width: auto; justify-content: flex-end; }`，收起按钮正确锚定右下角（实测 126.5×46，右边缘距视口 20px），不再遮挡下方页面点击。
- 发现并修正气泡尾巴定位：原先按气泡顶部固定偏移，短文案时会指向胸口；改为锚定立绘脸部高度（桌面 `bottom: 69px`、窄屏 `bottom: 46px`），所有文案长度下尾巴均指向页页脸侧。

## 实现核对
- `HomeWhisper.vue`：按 `homeWhisperMood` 切换 `greet / think / celebrate / encourage` 帧序与 `fx_sparkles / fx_confetti`；14 秒定时器仅在展开态推进；文案、收起 / 展开、动作变化重置首帧；卸载时清理 interval、帧 timeout 与 matchMedia 监听；帧图与特效预加载。
- `homeWhisper.ts`：原有时段文案池与 `buildHomeWhispers` 未改动；新增纯函数 `classifyHomeWhisper`、`homeWhisperMood` 与标签常量，便于单测。
- 素材：13 张透明 WebP 放入 `frontend/public/assistant/`（总计约 0.8 MB）；角色帧全部保持无身体练习本横线，透明底、640×800；头像 512×512。源 PNG 与生成脚本仍保留在 `.local/assistant-sprites/`（Git 忽略）。
- 样式：改动集中在 `frontend/src/styles/redesign/pages.css` 的 `.home-whisper*` 段落与 `pagepage-*` 关键帧；未新增主题文件、未触碰 `legacy.css`。
- 测试同步：`HomeWhisper.test.ts`（4 项）、`homeWhisper.test.ts`（3 项）、`StudentHomeView.test.ts`（跨日用例新增帧断言）、`e2e/home.spec.ts`（立绘加载 / 类型标签 / 换一句 / 收起展开）。

## 验证证据
- 全量 Vitest：**82 文件 / 642 项通过**（修改前基线 82 文件 / 639 项，新增 3 项）。
- `npm run type-check` 通过；`npm run build` 通过（`vue-tsc --noEmit && vite build`，构建产物正常）。
- 定向 E2E：`e2e/home.spec.ts` 在独立环境（前端 `5174` + 后端 `8010` + 测试库 + `deterministic_fake` Embedding / LLM + Worker，不触碰用户 `5173/8000` 开发服务）**1 passed**，包含新增小纸条断言与 1366×650 / 375 / 320 无横向溢出检查。
- 真实页面截图（1366×900）：初始“早上好…”（greet，`idle.webp`）→“小技巧…”（think，`think_01.webp` + 星屑）→“冷知识…”（celebrate，庆祝帧 + 彩屑）；气泡高度随文案 104 / 125 / 146px 自适应，底部与立绘对齐，尾巴始终指向脸部；收起态胶囊锚定右下角。
- 真实浏览器 14 秒轮换（`page.clock` 固定北京时间 00:30）：首条“夜猫子，这么晚还不睡是有什么心事吗？”+ `encourage_01.webp` + 星屑；14.3 秒后自动切到“凌晨了，脑子也需要休息；刷完这一题就早点睡吧。”+ `encourage_02.webp`，所有图片 `naturalWidth > 0`，无页面错误。
- 窄屏实测：375px 浮层 343×144、页面溢出 0；320px 浮层 288×144、页面溢出 0；收起态在正文流内左对齐胶囊按钮；无横向滚动条。
- `prefers-reduced-motion`：单测验证停在静态首帧；CSS 隐藏特效并关闭入场 / 文字动画。

## 未包含范围
- 本轮未把页页头像铺到学习助手聊天页、侧栏或空状态，避免超出“与首页学习小纸条合并”的需求范围；素材已按通用命名放入 `frontend/public/assistant/`，后续可直接复用。
- 未运行全部 31 项 Playwright E2E（本轮仅改动首页小纸条，已定向通过 `home.spec.ts`；其余页面与接口未受影响）。
