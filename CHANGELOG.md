# 更新记录 · Changelog

## v0.1.0 · 2026-12-31 (UTC)

首个带版本号的发布，包含自 `798759d` 以来的改动。

- 项目文献库支持离线检索、按位置续读、关联补充材料、记录证据与版本，以及导出和迁移校验。旧索引可先用 `plan` 预览。
- Windows 下区分沙箱身份、凭据缺失、读取或解密失败和 API 鉴权拒绝。需要 DPAPI 时，在获批的凭据所属用户环境中运行完整命令。
- 已有批次用 `--resume CACHE_ID` 续查。仅对已授权、无批次且校验通过的原文快照使用 `--submit-prepared CACHE_ID`，该命令会上传 PDF。提交状态不明时先人工核对。
- 156 项离线测试通过。单页合成样例真实解析完成，只创建一个批次并上传一次。此测试未评估论文内容准确率。

升级前备份安装目录，保留本机 `config.json`。解压附件后，将 `mineru-for-research` 文件夹放入 Codex 技能目录。需要 Python 3.10+ 和 `requests`。

### English

First tagged release, covering changes since `798759d`.

- Search project libraries offline, resume reading at saved locations, link supplements, track evidence and versions, and verify exports and migrations. Preview legacy indexes with `plan`.
- Windows diagnostics distinguish sandbox identity, missing credentials, access or decryption failures and API authentication rejection. For DPAPI, run the full command under the approved credential owner's account.
- Continue an existing batch with `--resume CACHE_ID`. Use `--submit-prepared CACHE_ID` only for an authorized, verified snapshot with no batch. It uploads the PDF. Reconcile uncertain submissions manually.
- All 156 offline tests passed. A live one-page synthetic test completed with one batch and one upload. Scientific accuracy was outside the test scope.

Back up your installation and retain your local `config.json`. Extract the attached ZIP and place the `mineru-for-research` folder in the Codex skills directory. Requires Python 3.10+ and `requests`.

**mineru-for-research-v0.1.0.zip** · SHA-256 `c5d25afa13c176cb32deead705820429128594497d855f3d2a83afe407977d0d`
