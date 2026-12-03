# SPDX-License-Identifier: MIT
"""鉴权依赖：token 解析角色，请求体自报角色一律不信任。"""
import time
from typing import Annotated
from fastapi import Header
from app.core.config import get

TOKENS = {
    "demo-handler": ("handler", "chen.yue"),
    "demo-legal": ("legal", "li.lawyer"),
    "demo-supervisor": ("supervisor", "wang.manager"),
    "demo-auditor": ("auditor", "zhao.audit"),
}


class AuthError(Exception):
    def __init__(self, msg):
        self.msg = msg
        super().__init__(msg)


def check_role_permission(role, permission):
    roles = get("auth", "roles", {}) or {}
    return permission in (roles.get(role) or [])


def resolve_token(token):
    """解析 token 为 (role, username)。未知 token 一律拒绝。"""
    if not token or token not in TOKENS:
        raise AuthError("无效或缺失的访问令牌")
    role, username = TOKENS[token]
    return {"role": role, "username": username}


def require(permission):
    """返回一个 FastAPI 依赖：校验 token 具备指定权限。"""
    def checker(
        x_token: Annotated[str | None, Header()] = None,
        authorization: Annotated[str | None, Header()] = None,
    ):
        raw = x_token
        if not raw and authorization and authorization.lower().startswith("bearer "):
            raw = authorization.split(" ", 1)[1].strip()
        user = resolve_token(raw)
        if not check_role_permission(user["role"], permission):
            raise AuthError("角色不具备所需权限：" + permission)
        return user
    return checker


def audit(username, action, detail):
    """审计留痕：演练环境仅打印到标准输出，不落库、不写业务数据。"""
    print(f"[AUDIT] {int(time.time())} {username} {action} {detail}")
