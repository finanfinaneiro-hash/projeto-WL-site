import csv
from datetime import date
from decimal import Decimal
from pathlib import Path
import re
import unicodedata

from parser_financeiro import converter_valor_br
from validador_datas import converter_data

MESES_PT_EN = {
    "jan": 1, "janeiro": 1, "january": 1,
    "fev": 2, "fevereiro": 2, "feb": 2, "february": 2,
    "mar": 3, "marco": 3, "março": 3, "march": 3,
    "abr": 4, "abril": 4, "apr": 4, "april": 4,
    "mai": 5, "maio": 5, "may": 5,
    "jun": 6, "junho": 6, "june": 6,
    "jul": 7, "julho": 7, "july": 7,
    "ago": 8, "agosto": 8, "aug": 8, "august": 8,
    "set": 9, "setembro": 9, "sep": 9, "sept": 9, "september": 9,
    "out": 10, "outubro": 10, "oct": 10, "october": 10,
    "nov": 11, "novembro": 11, "november": 11,
    "dez": 12, "dezembro": 12, "dec": 12, "december": 12,
}


def normalizar_texto(texto):
    if texto is None:
        return ""
    sem_acentos = "".join(
        ch
        for ch in unicodedata.normalize("NFD", str(texto))
        if unicodedata.category(ch) != "Mn"
    )
    return " ".join(sem_acentos.lower().strip().split())


def normalizar_nome_coluna(nome):
    return normalizar_texto(nome)


def ler_csv_com_encoding(caminho_arquivo):
    encodings = ["utf-8-sig", "utf-8", "cp1252", "latin-1"]
    for enc in encodings:
        try:
            with open(caminho_arquivo, mode="r", encoding=enc, newline="") as f:
                conteudo = f.read()
            return conteudo, enc, None
        except UnicodeDecodeError:
            continue
    return None, None, "Não foi possível ler o arquivo com codificações UTF-8, CP1252 ou Latin-1."


def detectar_delimitador_linha(linha):
    if not linha:
        return ";"
    return ";" if linha.count(";") >= linha.count(",") else ","


def localizar_indice_cabecalho(linhas_nao_vazias, delimitador):
    assinaturas_colunas = {
        "produto",
        "marca",
        "ranking",
        "vlr. liquido",
        "vlr liquido",
        "total liquido",
        "total líquido",
        "total prod.",
        "total prod",
        "data venc.",
        "data vencimento",
        "data emissao",
        "saldo devedor",
        "valor documento",
        "vendedor",
        "valor do movimento",
        "data recebimento",
        "faturamento (liquido de devolucoes)",
        "faturamento (líquido de devoluções)",
        "qtd vendas",
        "qtd. vend.",
        "qtd. vend",
        "qtd dev.",
        "mes",
        "mês",
    }

    melhor_indice = 0
    maior_pontuacao = 0

    for idx, linha in enumerate(linhas_nao_vazias):
        partes = [normalizar_nome_coluna(p) for p in linha.split(delimitador)]
        colunas_nao_vazias = [p for p in partes if p != ""]
        if len(colunas_nao_vazias) < 3:
            continue

        pontuacao = sum(1 for col in colunas_nao_vazias if col in assinaturas_colunas)
        if pontuacao > maior_pontuacao:
            maior_pontuacao = pontuacao
            melhor_indice = idx

    return melhor_indice if maior_pontuacao >= 2 else 0


def identificar_tipo_relatorio(conteudo_texto, colunas_normalizadas):
    texto_topo = normalizar_texto("\n".join(conteudo_texto.splitlines()[:12]))
    cols = set(colunas_normalizadas)

    if (
        "relacao de vendas por produto" in texto_topo
        or ("produto" in cols and ("total liquido" in cols or "total líquido" in cols))
        or ("produto" in cols and "marca" in cols and ("ranking" in cols or any(c.startswith("qtd. vend") or c.startswith("total liqui") or c.startswith("total líqui") for c in cols)))
    ):
        return "vendas_produto"

    if (
        "relacao de contas a receber" in texto_topo
        or (
            ("data venc." in cols or "data vencimento" in cols)
            and ("saldo devedor" in cols or "valor documento" in cols)
        )
    ):
        return "contas_receber"

    if (
        "vendedor" in cols
        and (
            "faturamento (liquido de devolucoes)" in cols
            or "faturamento (líquido de devoluções)" in cols
        )
    ):
        return "metas_vendedor"

    if (
        "relacao de vendas e devolucoes" in texto_topo
        or ("vendedor" in cols and ("vlr. liquido" in cols or "vlr liquido" in cols))
    ):
        return "vendas_vendedor"

    return "generico"


def obter_campo(linha_dict, mapa_colunas, candidatos):
    for cand in candidatos:
        chave_orig = mapa_colunas.get(normalizar_nome_coluna(cand))
        if chave_orig is not None:
            return linha_dict.get(chave_orig)
    return None


def obter_campo_por_prefixo(linha_dict, mapa_colunas, prefixos):
    for col_norm, chave_orig in mapa_colunas.items():
        for pref in prefixos:
            if col_norm.startswith(normalizar_nome_coluna(pref)):
                return linha_dict.get(chave_orig)
    return None


def _converter_data_ou_mes(valor_bruto, permitir_padrao_hoje=False):
    if valor_bruto is None or str(valor_bruto).strip() == "" or str(valor_bruto).strip() in {"-", "—", "R$", "R$ -"}:
        if permitir_padrao_hoje:
            hoje = date.today()
            return date(hoje.year, hoje.month, 1), None
        return None, "Data ou mês vazio."

    texto = str(valor_bruto).strip()
    data_iso, erro_data = converter_data(texto)
    if not erro_data and data_iso:
        return data_iso, None

    norm = normalizar_texto(texto)

    m_iso = re.fullmatch(r"(\d{4})[-/](\d{1,2})", norm)
    if m_iso:
        ano = int(m_iso.group(1))
        mes = int(m_iso.group(2))
        if 1 <= mes <= 12:
            return date(ano, mes, 1), None

    m_br = re.fullmatch(r"(\d{1,2})[-/](\d{2,4})", norm)
    if m_br:
        mes = int(m_br.group(1))
        ano_raw = int(m_br.group(2))
        ano = 2000 + ano_raw if ano_raw < 100 else ano_raw
        if 1 <= mes <= 12:
            return date(ano, mes, 1), None

    m_nome = re.fullmatch(r"([a-zç]+)[-/\s]+(\d{2,4})", norm)
    if m_nome:
        chave_mes = m_nome.group(1)
        ano_raw = int(m_nome.group(2))
        ano = 2000 + ano_raw if ano_raw < 100 else ano_raw
        if chave_mes in MESES_PT_EN:
            return date(ano, MESES_PT_EN[chave_mes], 1), None

    if permitir_padrao_hoje:
        hoje = date.today()
        return date(hoje.year, hoje.month, 1), None

    return None, erro_data or f"Data ou mês inválido: '{texto}'."


def _converter_valor_seguro(valor_bruto):
    if valor_bruto is None:
        return Decimal("0.00"), None

    texto = str(valor_bruto).strip()
    if texto == "" or texto in {"-", "—", "R$", "R$ -", "R$-"} or set(texto) == {"#"}:
        return Decimal("0.00"), None

    limpo = re.sub(r"^R\$\s*", "", texto, flags=re.IGNORECASE).strip()
    if limpo in {"", "-", "—"} or set(limpo) == {"#"}:
        return Decimal("0.00"), None

    return converter_valor_br(limpo)


def extrair_campos_por_relatorio(tipo_relatorio, linha_dict, mapa_colunas):
    if tipo_relatorio == "vendas_produto":
        data_bruta = obter_campo(linha_dict, mapa_colunas, ["data recebimento", "data", "mes", "mês"])
        codigo = obter_campo(linha_dict, mapa_colunas, ["codigo", "código"])
        produto = obter_campo(linha_dict, mapa_colunas, ["produto", "descricao", "descrição"])
        marca = obter_campo(linha_dict, mapa_colunas, ["marca", "fabricante"])
        marca_limpa = str(marca).strip() if marca and str(marca).strip() else ""

        desc_partes = [str(p).strip() for p in [codigo, produto] if p is not None and str(p).strip() != ""]
        descricao_bruta = " - ".join(desc_partes) if desc_partes else produto
        categoria_bruta = f"Marca: {marca_limpa}" if marca_limpa else "Vendas por Produto"

        valor_bruto = obter_campo(
            linha_dict,
            mapa_colunas,
            ["total liquido", "total líquido", "total liqui", "total líqui", "total prod.", "valor"],
        )
        if valor_bruto is None or str(valor_bruto).strip() == "" or set(str(valor_bruto).strip()) == {"#"}:
            valor_bruto = obter_campo_por_prefixo(linha_dict, mapa_colunas, ["total liqui", "total líqui", "total prod"])

        return data_bruta, descricao_bruta, categoria_bruta, valor_bruto, "VENDA_PRODUTO", marca_limpa

    if tipo_relatorio == "contas_receber":
        data_bruta = obter_campo(
            linha_dict,
            mapa_colunas,
            ["data venc.", "data vencimento", "data venc", "data emissao", "data emissão", "data"],
        )
        nome = obter_campo(linha_dict, mapa_colunas, ["nome", "cliente", "cli./forn."])
        documento = obter_campo(linha_dict, mapa_colunas, ["documento", "nr. nota", "codigo"])
        desc_partes = [str(p).strip() for p in [nome, documento] if p is not None and str(p).strip() != ""]
        descricao_bruta = " - ".join(desc_partes) if desc_partes else nome
        situacao = obter_campo(linha_dict, mapa_colunas, ["situacao", "situação"])
        situacao_limpa = str(situacao).strip().upper() if situacao and str(situacao).strip() else ""
        categoria_bruta = f"Contas a Receber ({str(situacao).strip()})" if situacao and str(situacao).strip() else "Contas a Receber"

        eh_bx = situacao_limpa == "BX" or situacao_limpa.startswith("BX ") or "BAIXADO" in situacao_limpa
        if eh_bx:
            valor_bruto = obter_campo(
                linha_dict,
                mapa_colunas,
                [
                    "valor documento",
                    "vlr. documento",
                    "valor doc.",
                    "valor doc",
                    "valor original",
                    "saldo devedor",
                    "vlr. saldo devedor",
                    "valor saldo devedor",
                    "saldo",
                    "valor liquido",
                    "valor líquido",
                    "valor",
                ],
            )
        else:
            valor_bruto = obter_campo(
                linha_dict,
                mapa_colunas,
                [
                    "saldo devedor",
                    "vlr. saldo devedor",
                    "valor saldo devedor",
                    "saldo",
                    "valor liquido",
                    "valor líquido",
                    "valor documento",
                    "valor",
                ],
            )

        tipo_documento = situacao_limpa if situacao_limpa else "BOLETO"
        return data_bruta, descricao_bruta, categoria_bruta, valor_bruto, tipo_documento, ""

    if tipo_relatorio == "vendas_vendedor":
        data_bruta = obter_campo(
            linha_dict,
            mapa_colunas,
            ["data/hora fechamento", "data/hora recebimento", "data fechamento", "data recebimento", "data emissao", "mes", "mês", "data"],
        )
        vendedor = obter_campo(linha_dict, mapa_colunas, ["vendedor"])
        cliente = obter_campo(linha_dict, mapa_colunas, ["cliente"])
        tipo_doc = obter_campo(linha_dict, mapa_colunas, ["tipo"])
        tipo_doc_limpo = str(tipo_doc).strip().upper() if tipo_doc and str(tipo_doc).strip() else "MOVIMENTO"
        desc_partes = [str(p).strip() for p in [tipo_doc_limpo, vendedor, cliente] if p is not None and str(p).strip() != ""]
        descricao_bruta = " | ".join(desc_partes) if desc_partes else vendedor
        categoria_bruta = f"Vendedor: {str(vendedor).strip()}" if vendedor and str(vendedor).strip() else "Vendas por Vendedor"
        valor_bruto = obter_campo(linha_dict, mapa_colunas, ["vlr. liquido", "vlr liquido", "valor liquido", "valor do movimento", "valor"])
        return data_bruta, descricao_bruta, categoria_bruta, valor_bruto, tipo_doc_limpo, ""

    if tipo_relatorio == "metas_vendedor":
        data_bruta = obter_campo(linha_dict, mapa_colunas, ["mes", "mês", "data"])
        codigo = obter_campo(linha_dict, mapa_colunas, ["codigo", "código"])
        vendedor = obter_campo(linha_dict, mapa_colunas, ["vendedor"])
        local = obter_campo(linha_dict, mapa_colunas, ["local"])
        desc_partes = [str(p).strip() for p in [codigo, vendedor, local] if p is not None and str(p).strip() != ""]
        descricao_bruta = " - ".join(desc_partes) if desc_partes else vendedor
        categoria_bruta = (
            f"Local: {str(local).strip()}"
            if local and str(local).strip()
            else (f"Vendedor: {str(vendedor).strip()}" if vendedor and str(vendedor).strip() else "Faturamento Vendedor")
        )
        valor_bruto = obter_campo(
            linha_dict,
            mapa_colunas,
            [
                "faturamento (liquido de devolucoes)",
                "faturamento (líquido de devoluções)",
                "vlr. liquido",
                "valor liquido",
                "valor",
            ],
        )
        return data_bruta, descricao_bruta, categoria_bruta, valor_bruto, "FAT_LIQUIDO", ""

    data_bruta = obter_campo(linha_dict, mapa_colunas, ["data", "data lancamento", "data lançamento", "data_lancamento", "mes", "mês"])
    descricao_bruta = obter_campo(linha_dict, mapa_colunas, ["descricao", "descrição", "historico", "histórico", "lancamento", "lançamento", "vendedor"])
    categoria_bruta = obter_campo(linha_dict, mapa_colunas, ["categoria", "tipo", "grupo", "local"])
    valor_bruto = obter_campo(linha_dict, mapa_colunas, ["vlr. liquido", "valor liquido", "faturamento (liquido de devolucoes)", "valor", "valor (r$)", "quantia"])
    return data_bruta, descricao_bruta, categoria_bruta, valor_bruto, "LANCAMENTO", ""


def importar_lancamentos_csv(caminho_csv):
    caminho = Path(caminho_csv)
    resultado = {
        "arquivo": str(caminho),
        "tipo_relatorio": "desconhecido",
        "validos": [],
        "erros": [],
        "erro_fatal": None,
    }

    if not caminho.exists():
        resultado["erro_fatal"] = f"Arquivo não encontrado: '{caminho}'."
        return resultado

    if not caminho.is_file():
        resultado["erro_fatal"] = f"O caminho informado não é um arquivo: '{caminho}'."
        return resultado

    if caminho.suffix.lower() != ".csv":
        resultado["erro_fatal"] = f"Formato inválido '{caminho.suffix}'. Esperado arquivo .csv."
        return resultado

    conteudo, _, erro_leitura = ler_csv_com_encoding(caminho)
    if erro_leitura:
        resultado["erro_fatal"] = erro_leitura
        return resultado

    if not conteudo or not conteudo.strip():
        resultado["erro_fatal"] = "O arquivo CSV está vazio."
        return resultado

    linhas_nao_vazias = [linha for linha in conteudo.splitlines() if linha.strip()]
    if not linhas_nao_vazias:
        resultado["erro_fatal"] = "O arquivo CSV não contém linhas de dados."
        return resultado

    linha_referencia_sep = next(
        (ln for ln in linhas_nao_vazias if ";" in ln or "," in ln),
        linhas_nao_vazias[0],
    )
    delimitador = detectar_delimitador_linha(linha_referencia_sep)

    indice_cabecalho = localizar_indice_cabecalho(linhas_nao_vazias, delimitador)
    linhas_tabela = linhas_nao_vazias[indice_cabecalho:]

    leitor = csv.DictReader(linhas_tabela, delimiter=delimitador)
    if not leitor.fieldnames:
        resultado["erro_fatal"] = "Não foi possível identificar o cabeçalho (nomes das colunas) do CSV."
        return resultado

    mapa_colunas = {normalizar_nome_coluna(col): col for col in leitor.fieldnames if col is not None}
    tipo_relatorio = identificar_tipo_relatorio(conteudo, list(mapa_colunas.keys()))
    resultado["tipo_relatorio"] = tipo_relatorio

    if tipo_relatorio == "vendas_produto":
        tem_data = True
        tem_valor = any(
            c in mapa_colunas or c.startswith(("total liqui", "total líqui", "total prod"))
            for c in ["total liquido", "total líquido", "valor"]
        ) or any(c.startswith(("total liqui", "total líqui", "total prod")) for c in mapa_colunas)
    elif tipo_relatorio == "contas_receber":
        tem_data = any(c in mapa_colunas for c in ["data venc.", "data vencimento", "data venc", "data emissao", "data"])
        tem_valor = any(
            c in mapa_colunas
            for c in ["saldo devedor", "vlr. saldo devedor", "valor saldo devedor", "saldo", "valor liquido", "valor documento", "valor"]
        )
    elif tipo_relatorio == "vendas_vendedor":
        tem_data = any(c in mapa_colunas for c in ["data/hora fechamento", "data/hora recebimento", "data fechamento", "data recebimento", "data emissao", "mes", "mês", "data"])
        tem_valor = any(c in mapa_colunas for c in ["vlr. liquido", "vlr liquido", "valor liquido", "valor do movimento", "valor"])
    elif tipo_relatorio == "metas_vendedor":
        tem_data = any(c in mapa_colunas for c in ["mes", "mês", "data"])
        tem_valor = any(
            c in mapa_colunas
            for c in ["faturamento (liquido de devolucoes)", "faturamento (líquido de devoluções)", "vlr. liquido", "valor liquido", "valor"]
        )
    else:
        tem_data = any(c in mapa_colunas for c in ["data", "data lancamento", "data_lancamento", "mes", "mês"])
        tem_valor = any(c in mapa_colunas for c in ["vlr. liquido", "valor liquido", "faturamento (liquido de devolucoes)", "valor", "valor (r$)", "quantia"])

    if not tem_data or not tem_valor:
        faltantes = []
        if not tem_data:
            faltantes.append("data")
        if not tem_valor:
            faltantes.append("valor líquido")
        resultado["erro_fatal"] = (
            f"Colunas obrigatórias ausentes para o relatório '{tipo_relatorio}': {', '.join(faltantes)}. "
            f"Colunas encontradas: {list(leitor.fieldnames)}"
        )
        return resultado

    linha_inicial_dados = indice_cabecalho + 2
    for numero_linha, linha in enumerate(leitor, start=linha_inicial_dados):
        if all((v is None or str(v).strip() == "") for v in linha.values()):
            continue

        data_bruta, descricao_bruta, categoria_bruta, valor_bruto, tipo_documento, marca_limpa = extrair_campos_por_relatorio(
            tipo_relatorio, linha, mapa_colunas
        )

        texto_check = f"{descricao_bruta or ''} {categoria_bruta or ''}".strip().lower()
        if "total geral" in texto_check and (data_bruta is None or str(data_bruta).strip() == ""):
            continue

        if (data_bruta is None or str(data_bruta).strip() == "") and (
            valor_bruto is None or str(valor_bruto).strip() == ""
        ) and tipo_relatorio != "vendas_produto":
            continue

        data_convertida, erro_data = _converter_data_ou_mes(
            data_bruta,
            permitir_padrao_hoje=(tipo_relatorio == "vendas_produto"),
        )
        valor_decimal, erro_valor = _converter_valor_seguro(valor_bruto)

        descricao_limpa = str(descricao_bruta).strip() if descricao_bruta is not None else ""
        if descricao_limpa == "":
            descricao_limpa = "Sem descrição"

        categoria_limpa = (
            str(categoria_bruta).strip()
            if categoria_bruta is not None and str(categoria_bruta).strip() != ""
            else "Não categorizada"
        )

        motivos_erro = []
        if erro_data:
            motivos_erro.append(f"Data: {erro_data}")
        if erro_valor:
            motivos_erro.append(f"Valor: {erro_valor}")

        if motivos_erro:
            resultado["erros"].append({
                "linha": numero_linha,
                "tipo_documento": tipo_documento,
                "motivo": " | ".join(motivos_erro),
                "dados_originais": dict(linha),
            })
        else:
            registro = {
                "linha": numero_linha,
                "data": data_convertida,
                "descricao": descricao_limpa,
                "categoria": categoria_limpa,
                "tipo_documento": tipo_documento,
                "valor": valor_decimal,
                "valor_original": valor_bruto,
            }
            if marca_limpa:
                registro["marca"] = marca_limpa
            resultado["validos"].append(registro)

    return resultado