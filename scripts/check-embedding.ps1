[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $projectRoot "backend"
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    throw "未找到 Python 环境：$python。请先完成本地环境安装。"
}

$code = @'
import asyncio
import json
import sys
import time

from app.core.config import Settings
from app.infrastructure.volcengine_embeddings import VolcengineMultimodalEmbeddingProvider


async def main() -> None:
    settings = Settings.load()
    provider = VolcengineMultimodalEmbeddingProvider(settings)
    started = time.perf_counter()
    try:
        result = await provider.embed_texts(["这是一次课程知识库向量连通测试"])
    finally:
        await provider.close()
    elapsed_ms = round((time.perf_counter() - started) * 1000)
    print(
        json.dumps(
            {
                "model": result.model,
                "dimension": result.dimension,
                "prompt_tokens": result.prompt_tokens,
                "elapsed_ms": elapsed_ms,
            },
            ensure_ascii=False,
        )
    )


try:
    asyncio.run(main())
except Exception as error:
    print(f"Embedding 连通检查失败：{error}", file=sys.stderr)
    raise SystemExit(1) from None
'@

Push-Location $backendRoot
try {
    $code | & $python -
    if ($LASTEXITCODE -ne 0) {
        throw "Embedding 连通检查失败，退出码：$LASTEXITCODE"
    }
}
finally {
    Pop-Location
}
