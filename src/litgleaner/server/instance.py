"""数据目录身份接口：只读，经本地安全检查后返回，供浏览器扩展恢复绑定（ADR 0026）。"""

from fastapi import FastAPI


def install_instance_routes(app: FastAPI, instance_id: str) -> None:
    @app.get("/api/instance")
    def instance() -> dict[str, str]:
        return {"instance_id": instance_id}
