import hashlib
import hmac
import json
import mimetypes
import os
import secrets
import tempfile
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from calculos_financeiros import calcular_indicadores_financeiros
from detector_duplicatas import detectar_possiveis_duplicatas
from importador_csv import (
    identificar_tipo_relatorio,
    ler_csv_com_encoding,
    localizar_indice_cabecalho,
    normalizar_nome_coluna,
)
from importador_excel import importar_lancamentos_excel
from parser_financeiro import formatar_valor_br
from processador_financeiro import (
    converter_para_json_seguro,
    enriquecer_lancamentos_para_exibicao,
    processar_relatorio_csv,
)


RAIZ_PROJETO = Path(__file__).resolve().parent.parent
PASTA_FRONTEND = RAIZ_PROJETO / "frontend"
PASTA_RELATORIOS_PADRAO = Path(
    os.environ.get(
        "PASTA_CADASTRO_REDE",
        r"C:\Users\AdminUser\Projeto Site WL\Sistema financeiro\dados_relatórios",
    )
)


def _hash_senha(senha, salt=None):
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt_hex.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt_hex}${dk.hex()}"


def _verificar_senha(senha_digitada, senha_armazenada):
    if not senha_digitada or not senha_armazenada:
        return False
    if senha_armazenada.startswith("pbkdf2_sha256$"):
        partes = senha_armazenada.split("$", 2)
        if len(partes) != 3:
            return False
        _, salt_hex, hash_hex = partes
        dk = hashlib.pbkdf2_hmac("sha256", senha_digitada.encode("utf-8"), salt_hex.encode("utf-8"), 120_000)
        return hmac.compare_digest(dk.hex(), hash_hex)
    return hmac.compare_digest(senha_digitada, senha_armazenada)


def _carregar_usuarios_autorizados():
    """
    Carrega usuários autorizados a partir de:
    1) Variável de ambiente WL_USUARIOS_JSON (ex.: '{"ana":"senha123","carlos":"senha456"}')
    2) Caso não definida, usa WL_USUARIO / WL_SENHA (padrão 'admin' / 'wl@2026').
    """
    raw_json = os.environ.get("WL_USUARIOS_JSON", "").strip()
    usuarios_map = {}

    if raw_json:
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, dict):
                for user, pwd in parsed.items():
                    u = str(user).strip()
                    if u and pwd is not None:
                        s = str(pwd)
                        usuarios_map[u] = s if s.startswith("pbkdf2_sha256$") else _hash_senha(s)
        except json.JSONDecodeError:
            pass

    if not usuarios_map:
        u_padrao = os.environ.get("WL_USUARIO", "admin").strip() or "admin"
        s_padrao = os.environ.get("WL_SENHA", "wl@2026")
        usuarios_map[u_padrao] = _hash_senha(s_padrao)

    return usuarios_map


USUARIOS_AUTORIZADOS = _carregar_usuarios_autorizados()
CHAVE_ASSINATURA = os.environ.get("WL_CHAVE_SESSAO", secrets.token_hex(32))
NOME_COOKIE_SESSAO = "wl_sessao"
TEMPO_VIDA_SESSAO_SEG = 60 * 60 * 24

_CACHE_AUTO_SYNC = {
    "assinatura": None,
    "payload": None,
}


def _gerar_token_sessao(usuario):
    expira_em = int(time.time()) + TEMPO_VIDA_SESSAO_SEG
    payload = f"{usuario}:{expira_em}"
    assinatura = hmac.new(
        CHAVE_ASSINATURA.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{usuario}|{expira_em}|{assinatura}"


def _validar_token_sessao(token):
    if not token or token.count("|") != 2:
        return None
    usuario, expira_str, assinatura = token.split("|", 2)
    try:
        expira_em = int(expira_str)
    except ValueError:
        return None
    if int(time.time()) > expira_em:
        return None
    if usuario not in USUARIOS_AUTORIZADOS:
        return None
    payload = f"{usuario}:{expira_em}"
    esperada = hmac.new(
        CHAVE_ASSINATURA.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if hmac.compare_digest(assinatura, esperada):
        return usuario
    return None


def extrair_arquivo_multipart(corpo_bytes, content_type):
    if not content_type or "boundary=" not in content_type:
        return None, None

    boundary_str = content_type.split("boundary=", 1)[1].strip()
    if boundary_str.startswith('"') and boundary_str.endswith('"'):
        boundary_str = boundary_str[1:-1]

    delimitador = ("--" + boundary_str).encode("utf-8")
    partes = corpo_bytes.split(delimitador)

    for parte in partes:
        if b"filename=" not in parte:
            continue

        separador = b"\r\n\r\n"
        if separador not in parte:
            separador = b"\n\n"
            if separador not in parte:
                continue

        cabecalho_parte, resto = parte.split(separador, 1)
        cabecalho_texto = cabecalho_parte.decode("utf-8", errors="replace")

        nome_arquivo = None
        for linha in cabecalho_texto.splitlines():
            if "content-disposition:" in linha.lower() and "filename=" in linha.lower():
                trecho = linha.split("filename=", 1)[1].strip()
                if trecho.startswith('"'):
                    fim = trecho.find('"', 1)
                    nome_arquivo = trecho[1:fim] if fim != -1 else trecho[1:]
                else:
                    nome_arquivo = trecho.split(";", 1)[0].strip()
                break

        if not nome_arquivo:
            continue

        conteudo_arquivo = resto
        if conteudo_arquivo.endswith(b"\r\n"):
            conteudo_arquivo = conteudo_arquivo[:-2]
        elif conteudo_arquivo.endswith(b"\n"):
            conteudo_arquivo = conteudo_arquivo[:-1]

        return Path(nome_arquivo).name, conteudo_arquivo

    return None, None


def processar_upload_arquivo(nome_arquivo, conteudo_bytes):
    extensao = Path(nome_arquivo).suffix.lower()
    if extensao not in {".csv", ".xlsx"}:
        return {
            "sucesso": False,
            "erro_fatal": f"Formato '{extensao}' não suportado. Envie um arquivo .csv ou .xlsx.",
            "arquivo": nome_arquivo,
            "tipo_relatorio": "desconhecido",
            "lancamentos": [],
            "erros": [],
            "duplicatas": [],
            "indicadores": None,
        }

    with tempfile.NamedTemporaryFile(delete=False, suffix=extensao) as tmp:
        tmp.write(conteudo_bytes)
        caminho_tmp = Path(tmp.name)

    try:
        if extensao == ".csv":
            resultado = processar_relatorio_csv(caminho_tmp, salvar_json=False)
            resultado["arquivo"] = nome_arquivo
            return resultado

        importacao = importar_lancamentos_excel(caminho_tmp)
        if importacao["erro_fatal"]:
            return {
                "sucesso": False,
                "erro_fatal": importacao["erro_fatal"],
                "arquivo": nome_arquivo,
                "tipo_relatorio": importacao["tipo_relatorio"],
                "lancamentos": [],
                "erros": [],
                "duplicatas": [],
                "indicadores": None,
            }

        dup_res = detectar_possiveis_duplicatas(importacao["validos"])
        indicadores = calcular_indicadores_financeiros(dup_res["lancamentos"])
        lancamentos_exibicao = enriquecer_lancamentos_para_exibicao(dup_res["lancamentos"])

        indicadores_exibicao = dict(indicadores)
        indicadores_exibicao["formatados"] = {
            "total_receitas": formatar_valor_br(indicadores["total_receitas"]),
            "total_devolucoes": formatar_valor_br(indicadores["total_devolucoes"]),
            "receita_liquida": formatar_valor_br(indicadores["receita_liquida"]),
            "total_despesas": formatar_valor_br(indicadores["total_despesas"]),
            "saldo_liquido": formatar_valor_br(indicadores["saldo_liquido"]),
            "media_receita": formatar_valor_br(indicadores["media_receita"]),
            "media_devolucao": formatar_valor_br(indicadores["media_devolucao"]),
            "media_despesa": formatar_valor_br(indicadores["media_despesa"]),
        }

        return {
            "sucesso": True,
            "erro_fatal": None,
            "arquivo": nome_arquivo,
            "tipo_relatorio": importacao["tipo_relatorio"],
            "lancamentos": lancamentos_exibicao,
            "erros": importacao["erros"],
            "duplicatas": dup_res["suspeitas"],
            "indicadores": indicadores_exibicao,
        }
    finally:
        if caminho_tmp.exists():
            caminho_tmp.unlink()


def _detectar_tipo_rapido(caminho_arquivo):
    ext = caminho_arquivo.suffix.lower()
    if ext == ".csv":
        conteudo, _, erro = ler_csv_com_encoding(caminho_arquivo)
        if erro or not conteudo:
            return "generico"
        linhas = [ln for ln in conteudo.splitlines() if ln.strip()]
        if not linhas:
            return "generico"
        ref = next((ln for ln in linhas if ";" in ln or "," in ln), linhas[0])
        sep = ";" if ref.count(";") >= ref.count(",") else ","
        idx_cab = localizar_indice_cabecalho(linhas, sep)
        cols = [normalizar_nome_coluna(c) for c in linhas[idx_cab].split(sep)]
        return identificar_tipo_relatorio(conteudo, cols)

    if ext == ".xlsx":
        importacao = importar_lancamentos_excel(caminho_arquivo)
        return importacao.get("tipo_relatorio") or "generico"

    return "generico"


def _processar_arquivo_em_disco(caminho_arquivo):
    ext = caminho_arquivo.suffix.lower()
    if ext == ".csv":
        res = processar_relatorio_csv(caminho_arquivo, salvar_json=False)
        res["arquivo"] = caminho_arquivo.name
        return res
    return processar_upload_arquivo(caminho_arquivo.name, caminho_arquivo.read_bytes())


def sincronizar_pasta_relatorios(pasta_alvo=None):
    pasta = Path(pasta_alvo) if pasta_alvo else PASTA_RELATORIOS_PADRAO
    if not pasta.exists() or not pasta.is_dir():
        return {
            "sucesso": False,
            "pasta": str(pasta),
            "erro": f"Pasta não encontrada ou inacessível: '{pasta}'.",
            "assinatura": None,
            "bases": {},
        }

    arquivos = []
    for item in pasta.iterdir():
        if item.is_file() and item.suffix.lower() in {".csv", ".xlsx"}:
            try:
                st = item.stat()
                arquivos.append((st.st_mtime_ns, st.st_size, item))
            except OSError:
                continue

    arquivos.sort(key=lambda t: t[0], reverse=True)
    assinatura = "|".join(f"{arq.name}:{mtime}:{size}" for mtime, size, arq in arquivos)

    if _CACHE_AUTO_SYNC["assinatura"] == assinatura and _CACHE_AUTO_SYNC["payload"] is not None:
        return _CACHE_AUTO_SYNC["payload"]

    escolhidos = {
        "produtos": None,
        "vendedores": None,
        "inadimplencia": None,
        "geral": None,
    }

    for _, _, arq in arquivos:
        tipo = _detectar_tipo_rapido(arq).lower()
        if ("produto" in tipo or "sku" in tipo) and escolhidos["produtos"] is None:
            escolhidos["produtos"] = arq
        elif ("vendedor" in tipo or "meta" in tipo) and escolhidos["vendedores"] is None:
            escolhidos["vendedores"] = arq
        elif ("receber" in tipo or "inadimpl" in tipo) and escolhidos["inadimplencia"] is None:
            escolhidos["inadimplencia"] = arq
        elif escolhidos["geral"] is None:
            escolhidos["geral"] = arq

        if all(escolhidos.values()):
            break

    bases = {}
    for chave, arq in escolhidos.items():
        if arq is not None:
            bases[chave] = _processar_arquivo_em_disco(arq)

    payload = {
        "sucesso": True,
        "pasta": str(pasta),
        "erro": None,
        "assinatura": assinatura,
        "total_arquivos_na_pasta": len(arquivos),
        "bases": bases,
    }
    _CACHE_AUTO_SYNC["assinatura"] = assinatura
    _CACHE_AUTO_SYNC["payload"] = payload
    return payload


class ManipuladorRequisicoes(BaseHTTPRequestHandler):
    def _usuario_autenticado(self):
        cabecalho_cookie = self.headers.get("Cookie", "")
        if not cabecalho_cookie:
            return None
        jar = cookies.SimpleCookie()
        try:
            jar.load(cabecalho_cookie)
        except cookies.CookieError:
            return None
        morsel = jar.get(NOME_COOKIE_SESSAO)
        if not morsel:
            return None
        return _validar_token_sessao(morsel.value)

    def _enviar_json(self, payload, status=200, headers_extras=None):
        corpo = json.dumps(converter_para_json_seguro(payload), ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        if headers_extras:
            for chave, valor in headers_extras.items():
                self.send_header(chave, valor)
        self.end_headers()
        self.wfile.write(corpo)

    def _servir_arquivo_estatico(self, caminho_relativo):
        resolvido = (PASTA_FRONTEND / caminho_relativo).resolve()
        pasta_base = PASTA_FRONTEND.resolve()
        if not str(resolvido).startswith(str(pasta_base)) or not resolvido.is_file():
            self.send_error(404, "Arquivo não encontrado.")
            return

        tipo_mime, _ = mimetypes.guess_type(str(resolvido))
        if not tipo_mime:
            tipo_mime = "application/octet-stream"
        if tipo_mime.startswith("text/") or tipo_mime in ("application/json", "application/javascript"):
            tipo_mime = f"{tipo_mime}; charset=utf-8"

        conteudo = resolvido.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", tipo_mime)
        self.send_header("Content-Length", str(len(conteudo)))
        self.end_headers()
        self.wfile.write(conteudo)

    def do_GET(self):
        parsed = urlparse(self.path)
        caminho_url = parsed.path

        if caminho_url == "/api/sessao":
            usuario = self._usuario_autenticado()
            self._enviar_json({"autenticado": bool(usuario), "usuario": usuario}, status=200)
            return

        if caminho_url == "/api/auto-sync":
            if not self._usuario_autenticado():
                self._enviar_json({"sucesso": False, "erro": "Não autenticado."}, status=401)
                return
            qs = parse_qs(parsed.query)
            pasta_param = qs.get("pasta", [None])[0]
            resultado = sincronizar_pasta_relatorios(pasta_param)
            self._enviar_json(resultado, status=200)
            return

        if caminho_url in ("/", "/index.html"):
            self._servir_arquivo_estatico("index.html")
            return

        if caminho_url.startswith("/"):
            self._servir_arquivo_estatico(caminho_url.lstrip("/"))
            return

        self.send_error(404, "Rota não encontrada.")

    def do_POST(self):
        caminho_url = urlparse(self.path).path

        if caminho_url == "/api/login":
            tamanho = int(self.headers.get("Content-Length", "0"))
            corpo_bytes = self.rfile.read(tamanho) if tamanho > 0 else b"{}"
            try:
                dados = json.loads(corpo_bytes.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._enviar_json({"sucesso": False, "erro": "Requisição de login inválida."}, status=400)
                return

            usuario = str(dados.get("usuario", "")).strip()
            senha = str(dados.get("senha", ""))

            hash_esperado = USUARIOS_AUTORIZADOS.get(usuario)
            if hash_esperado and _verificar_senha(senha, hash_esperado):
                token = _gerar_token_sessao(usuario)
                cookie_header = (
                    f"{NOME_COOKIE_SESSAO}={token}; HttpOnly; Path=/; SameSite=Lax; "
                    f"Max-Age={TEMPO_VIDA_SESSAO_SEG}"
                )
                self._enviar_json(
                    {"sucesso": True, "usuario": usuario},
                    status=200,
                    headers_extras={"Set-Cookie": cookie_header},
                )
                return

            self._enviar_json({"sucesso": False, "erro": "Usuário ou senha inválidos."}, status=401)
            return

        if caminho_url == "/api/logout":
            cookie_header = f"{NOME_COOKIE_SESSAO}=; HttpOnly; Path=/; SameSite=Lax; Max-Age=0"
            self._enviar_json(
                {"sucesso": True},
                status=200,
                headers_extras={"Set-Cookie": cookie_header},
            )
            return

        if caminho_url != "/api/upload":
            self._enviar_json({"sucesso": False, "erro_fatal": "Rota inválida."}, status=404)
            return

        if not self._usuario_autenticado():
            self._enviar_json({"sucesso": False, "erro_fatal": "Não autenticado."}, status=401)
            return

        tamanho = int(self.headers.get("Content-Length", "0"))
        if tamanho <= 0:
            self._enviar_json({"sucesso": False, "erro_fatal": "Nenhum arquivo enviado."}, status=400)
            return

        corpo_bytes = self.rfile.read(tamanho)
        content_type = self.headers.get("Content-Type", "")
        nome_arquivo, conteudo_arquivo = extrair_arquivo_multipart(corpo_bytes, content_type)

        if not nome_arquivo or conteudo_arquivo is None:
            self._enviar_json(
                {"sucesso": False, "erro_fatal": "Não foi possível identificar o arquivo enviado."},
                status=400,
            )
            return

        resultado = processar_upload_arquivo(nome_arquivo, conteudo_arquivo)
        status_http = 200 if resultado.get("sucesso") else 400
        self._enviar_json(resultado, status=status_http)

    def log_message(self, formato, *args):
        return


def iniciar_servidor(host="127.0.0.1", porta=8000):
    PASTA_RELATORIOS_PADRAO.mkdir(parents=True, exist_ok=True)
    servidor = ThreadingHTTPServer((host, porta), ManipuladorRequisicoes)
    print(f"Servidor financeiro rodando em http://{host}:{porta}")
    print(f"Monitorando pasta de relatórios: {PASTA_RELATORIOS_PADRAO}")
    print(f"Usuários autorizados: {', '.join(USUARIOS_AUTORIZADOS.keys())}")
    print("Pressione Ctrl+C para encerrar.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    iniciar_servidor()