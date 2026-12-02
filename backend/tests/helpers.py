import httpx

from projeta.db import uow
from projeta.identity import auth, workspaces
from projeta.work import projects

NOBODY = "00000000-0000-0000-0000-000000000000"


def make_user(
    name: str, email: str | None = None, allotment: str = "", full_name: str = ""
) -> dict:
    """Cria a pessoa como o login pelo GIA faria (sem rede); a matrícula é o nome em maiúsculas.

    `full_name` é o nome que o GIA devolveria (padrão: o próprio `name`); serve para casar com
    o titular da unidade em `org_unit_heads`.
    """
    with uow(NOBODY) as ctx:
        u = auth.provision_user(
            ctx, name, full_name or name, email or f"{name.lower()}@ex.com", allotment=allotment
        )
    with uow(u["id"]) as ctx:
        u["personal_ws"] = workspaces.list_my_workspaces(ctx)[0]["id"]
    return u


def make_team(owner: dict, name: str = "Equipe") -> str:
    with uow(owner["id"]) as ctx:
        return workspaces.create_team_workspace(ctx, name)["id"]


def join(owner: dict, ws: str, user: dict, role: str) -> None:
    with uow(owner["id"]) as ctx:
        inv = workspaces.create_invitation(ctx, ws, user["email"], role)
    with uow(user["id"]) as ctx:
        workspaces.accept_invitation(ctx, user, inv["token"])


def make_project(
    owner: dict, ws: str, name: str = "Projeto", members: tuple[dict, ...] = ()
) -> str:
    with uow(owner["id"]) as ctx:
        pid = projects.create_project(ctx, ws, name)["id"]
        for m in members:
            projects.add_project_member(ctx, pid, m["id"])
    return pid


class FakeGia:
    """GIA simulado: troca `httpx.post` e guarda as chamadas para os testes inspecionarem."""

    def __init__(self) -> None:
        self.accounts: dict[str, dict] = {}
        self.calls: list[dict] = []
        self.down: Exception | None = None
        self.status: int | None = None  # força um HTTP fixo (ex.: 500)

    def add(self, matricula: str, password: str = "senha-gia", **profile) -> None:  # noqa: S107
        self.accounts[matricula.upper()] = {"password": password, "profile": profile}

    def post(self, url: str, json: dict, **kwargs) -> httpx.Response:
        self.calls.append({"url": url, "json": json, **kwargs})
        req = httpx.Request("POST", url)
        if self.down:
            raise self.down
        if self.status:
            return httpx.Response(self.status, json={"erro": "falha"}, request=req)
        acc = self.accounts.get(json["matricula"])
        if not acc or acc["password"] != json["senha"]:
            return httpx.Response(401, json={"erro": "Usuário ou senha inválidos."}, request=req)
        return httpx.Response(
            200, json={"cd_usuario": 1000 + len(self.calls), **acc["profile"]}, request=req
        )


def install_fake_gia(monkeypatch) -> FakeGia:
    fake = FakeGia()
    monkeypatch.setattr(httpx, "post", fake.post)
    return fake


FILEHUB_URL = "https://filehub.teste"
FILEHUB_KEY = "chave-de-teste"


class FakeFileHub:
    """FileHub simulado: responde em FILEHUB_URL e repassa o resto (ex.: o GIA falso)."""

    def __init__(self, prev_post, prev_get) -> None:
        self.prev_post, self.prev_get = prev_post, prev_get
        self.objects: dict[str, bytes] = {}
        self.expired: set[str] = set()
        self.calls: list[dict] = []
        self.down: Exception | None = None
        self.reply: tuple[int, dict] | None = None  # força status + corpo no envio

    def _mine(self, url: str) -> bool:
        return url.startswith(FILEHUB_URL)

    def post(self, url: str, json: dict | None = None, **kwargs) -> httpx.Response:
        if not self._mine(url):
            return self.prev_post(url, json=json, **kwargs)
        self.calls.append({"method": "POST", "url": url, "json": json, **kwargs})
        req = httpx.Request("POST", url)
        if self.down:
            raise self.down
        if kwargs.get("headers", {}).get("APP-KEY") != FILEHUB_KEY:
            return httpx.Response(
                401, json={"status": False, "message": "Acesso não autorizado."}, request=req
            )
        if url.endswith("/api/upload/delete"):
            fid = (json or {}).get("file_id")
            if fid not in self.objects:
                return httpx.Response(404, json={"status": False}, request=req)
            self.expired.add(fid)
            return httpx.Response(200, json={"status": True}, request=req)
        if self.reply:
            return httpx.Response(self.reply[0], json=self.reply[1], request=req)
        import base64 as b64
        import uuid

        raw = (json or {})["base64"]
        assert raw.startswith("data:") and ";base64," in raw
        fid = str(uuid.uuid4())
        self.objects[fid] = b64.b64decode(raw.split(",", 1)[1])
        return httpx.Response(
            200,
            json={"result": True, "data": {"file_id": fid, "file_size": len(self.objects[fid])}},
            request=req,
        )

    def get(self, url: str, **kwargs) -> httpx.Response:
        if not self._mine(url):
            return self.prev_get(url, **kwargs)
        self.calls.append({"method": "GET", "url": url, **kwargs})
        req = httpx.Request("GET", url)
        if self.down:
            raise self.down
        fid = url.rsplit("/", 1)[1]
        if fid not in self.objects:
            return httpx.Response(404, json={"status": False}, request=req)
        return httpx.Response(200, content=self.objects[fid], request=req)


def install_fake_filehub(monkeypatch, configured: bool = True) -> FakeFileHub:
    from projeta.settings import get_settings

    cfg = get_settings()
    monkeypatch.setattr(cfg, "filehub_url", FILEHUB_URL if configured else "")
    monkeypatch.setattr(cfg, "filehub_app_key", FILEHUB_KEY if configured else "")
    fake = FakeFileHub(httpx.post, httpx.get)
    monkeypatch.setattr(httpx, "post", fake.post)
    monkeypatch.setattr(httpx, "get", fake.get)
    return fake
