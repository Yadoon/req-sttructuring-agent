# Tasks: Skill Incremental Update

## 1. Skill 元数据结构

- [x] 1.1 定义 meta 字段数据结构类 `src/skills/meta_validator.py`，包含 version、created_at、updated_at、model、source_corpus、incremental 的类型定义和校验逻辑
- [x] 1.2 实现 meta 初始化函数 `init_meta(skill_name, corpus_info)`，生成默认 meta 结构（version="1.0"，时间戳为空列表）
- [x] 1.3 实现 meta 校验函数 `validate_meta(meta_dict)`，校验必填字段、version 格式（semver major.minor）、时间格式（ISO 8601）、incremental status 枚举值
- [x] 1.4 实现向后兼容读取函数 `load_skill(skill_path)`，自动检测 meta 字段是否存在，缺失时返回 warning 并初始化
- [x] 1.5 实现 Skill YAML 序列化函数 `save_skill(skill_path, skill_data)`，确保 meta 和 fields 分别独立序列化，保留缩进格式

## 2. 增量更新主脚本

- [x] 2.1 创建 `scripts/skill_update.py`，实现 argparse 命令行参数解析：
  - 位置参数：`skill_name`（不含 .yaml）、`corpus_file`
  - 可选参数：`--dry-run`、`--auto-merge`、`--verbose`、`--model`
  - 查询参数：`--show-meta`、`--show-incremental`（与 corpus_file 互斥）
- [x] 2.2 实现参数校验逻辑：skill_name 为空时报错退出码 1，corpus_file 不存在时报错退出码 1，`--show-meta`/`--show-incremental` 与 corpus_file 互斥校验
- [x] 2.3 实现 `show_meta(skill_name)`：读取 Skill YAML，输出完整 meta 信息（含版本、来源、更新时间）
- [x] 2.4 实现 `show_incremental(skill_name)`：读取 Skill YAML，按时间倒序输出 incremental 记录列表

## 3. 语料处理与分析

- [x] 3.1 实现语料读取函数 `read_corpus(corpus_file, max_length=3000)`，支持 Markdown/YAML 格式，超长时截断前 3000 字符，verbose 模式输出截断提示
- [x] 3.2 实现现有字段提取函数 `extract_existing_field_names(skill_data)`，从 Skill YAML fields 中提取所有字段的 name 列表
- [x] 3.3 实现 LLM prompt 构建函数 `build_incremental_prompt(existing_field_names, corpus_content)`，使用 design 中的 prompt 模板
- [x] 3.4 实现 LLM 调用函数 `call_llm(prompt, model=None)`，复用项目已有的 openai SDK，支持从 config.yaml 读取默认模型或通过 `--model` 覆盖
- [x] 3.5 实现 LLM 响应解析函数 `parse_llm_response(response_text)`，提取 JSON 并解析为 `{new_fields, modified_fields, reason}`，解析失败时重试 1 次，仍失败则退出码 2

## 4. 变更应用与合并

- [x] 4.1 实现变更预览函数 `print_diff_preview(diff_result, verbose=False)`，输出新增字段列表、修改字段对比、估算 token 数，verbose 模式输出 LLM 分析过程和完整 diff
- [x] 4.2 实现人工确认函数 `confirm_changes()`，输出变更摘要后等待用户输入 Y/N，默认模式（非 --auto-merge）必须经过此步骤
- [x] 4.3 实现新字段追加函数 `apply_new_fields(skill_data, new_fields)`，将新字段追加到 fields 列表末尾
- [x] 4.4 实现字段修改函数 `apply_modified_fields(skill_data, modified_fields)`，按 name 匹配已有字段并更新 ask/pitfall/required 等属性
- [x] 4.5 实现字段废弃函数 `mark_deprecated_fields(skill_data, deprecated_field_names)`，不删除字段，仅设置 `deprecated: true`
- [x] 4.6 实现版本号自动递增函数 `bump_version(meta)`，minor 版本号 +1，返回新版本号字符串
- [x] 4.7 实现 incremental 记录构建函数 `build_incremental_entry(version, corpus_file, diff_result, model, status)`，包含 diff_summary、added_fields、modified_fields、deprecated_fields、status（applied/dry-run）

## 5. 主流程编排

- [x] 5.1 实现主流程函数 `run_update(skill_name, corpus_file, dry_run=False, auto_merge=False, verbose=False, model=None)`，串联完整流程：
  1. 读取现有 Skill YAML（无 meta 则初始化）
  2. 读取并截断新语料
  3. 提取已有字段名列表
  4. 调用 LLM 增量分析
  5. 解析变更结果
  6. dry-run 模式：输出预览并退出
  7. 非 auto-merge 模式：等待用户确认
  8. 应用变更到 Skill 数据
  9. 更新 meta 版本和时间戳
  10. 构建并追加 incremental 记录
  11. 保存 Skill YAML
- [x] 5.2 实现文件锁机制 `acquire_lock(skill_name)` / `release_lock(skill_name)`，通过检查 `.lock` 文件防止并发更新
- [x] 5.3 实现"未发现新字段"场景检测：LLM 返回的 new_fields 和 modified_fields 均为空时，提示"无需更新"并以退出码 4 退出

## 6. 配置扩展

- [x] 6.1 在 `configs/config.yaml` 中新增 `skill_update` 配置段，包含：
  - `default_model`: 默认 LLM 模型名
  - `default_dry_run`: 默认是否 dry-run（bool）
  - `max_corpus_length`: 语料截断长度（默认 3000）
  - `llm_retry_count`: LLM 失败重试次数（默认 1）
- [x] 6.2 实现配置读取函数 `load_skill_update_config()`，支持命令行参数覆盖配置文件默认值

## 7. 目录结构创建

- [x] 7.1 创建 `corpus/` 根目录
- [x] 7.2 创建 `corpus/nature_req/` 子目录，用于存放原始策划案语料
- [x] 7.3 创建 `src/skills/definitions/` 目录（若不存在），确认现有 Skill YAML 文件路径

## 8. 单元测试

- [x] 8.1 创建 `tests/test_skill_update.py`，编写 meta_validator 相关测试：
  - 校验 valid meta 结构通过
  - 校验缺失必填字段失败
  - 校验 version 格式错误失败
  - 校验 incremental status 非法值失败
- [x] 8.2 编写语料处理测试：
  - 正常读取语料文件
  - 超长语料截断至 3000 字符
  - 语料文件不存在抛出异常
- [x] 8.3 编写字段提取测试：
  - 从 Skill YAML 正确提取字段名列表
  - 处理无 fields 的空 Skill
- [x] 8.4 编写变更应用测试：
  - 新字段追加到 fields 末尾
  - 按 name 匹配并修改已有字段
  - 标记废弃字段不删除
  - 版本号正确递增（"1.0" → "1.1"）
- [x] 8.5 编写 incremental 记录构建测试：
  - 正确构建 applied 状态记录
  - 正确构建 dry-run 状态记录
  - 记录追加到列表头部
- [x] 8.6 编写命令行参数解析测试：
  - 缺少必需参数退出码 1
  - --dry-run 标志正确解析
  - --auto-merge 标志正确解析
  - --show-meta/--show-incremental 互斥校验

## 9. 现有 Skill YAML 迁移

- [x] 9.1 编写迁移脚本 `scripts/migrate_meta.py`，为 `src/skills/definitions/` 下所有现有 Skill YAML 批量补充 meta 字段
- [x] 9.2 迁移后校验所有 Skill YAML 的 meta 字段完整性 (migration ran successfully: 2/4 updated, 2 already had meta)
- [x] 9.3 更新 README 或文档说明 meta 字段的使用方法和增量更新流程
