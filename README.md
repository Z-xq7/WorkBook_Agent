# Personalized Workbook System

本仓库用于实现“基于大语言模型的个性化练习册系统”。当前开发阶段是账号认证与端到端工程骨架。

## 本地前置条件

- Python 3.11 或更高版本
- Node.js 18 或更高版本
- PostgreSQL（使用本机安装的二进制，不要求 Docker）

## 首次准备

在项目根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e "backend[dev]"
.\scripts\bootstrap-local.ps1
```

初始化脚本在 `.local/` 下创建项目专用的 PostgreSQL 集群和开发、测试两个数据库。两个数据库使用独立的最小权限角色；密码和签名密钥只写入被 Git 忽略的本地文件。脚本可以重复执行，不会重置已有数据库。

如果无法自动发现 PostgreSQL，可显式指定安装目录：

```powershell
.\scripts\bootstrap-local.ps1 -PostgresBin "D:\path\to\PostgreSQL\bin"
```

## 后端检查

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m pytest
..\.venv\Scripts\python.exe -m ruff check .
..\.venv\Scripts\python.exe -m mypy app
```

当前阶段不安装 pgvector，也不创建 Docker 配置；它们将在对应功能进入开发时再引入。
