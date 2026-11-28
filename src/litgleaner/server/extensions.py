from fastapi import FastAPI

from litgleaner.server.audit import install_audit_routes
from litgleaner.server.principle import install_principle_routes
from litgleaner.server.public_review import install_public_review_routes
from litgleaner.server.zotero_settings import install_zotero_routes


def install_extension_routes(app: FastAPI) -> None:
    install_audit_routes(app)
    install_principle_routes(app)
    install_zotero_routes(app)
    install_public_review_routes(app)
