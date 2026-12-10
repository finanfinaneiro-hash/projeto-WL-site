from pathlib import Path

try:
    import openpyxl
except ImportError:
    openpyxl = None

from importador_csv import (
    extrair_campos_por_relatorio,
    identificar_tipo_relatorio,
    normalizar_nome_coluna,
    normalizar_texto,
)
from parser_financeiro import converter_valor_br
from validador_datas import converter_data


def localizar_linha_cabecalho_excel(linhas_matriz):
    """
    Recebe uma lista de linhas (cada linha é uma lista de células) e encontra
    qual linha contém o cabeçalho real da tabela.
    Retorna o índice (0-based) na lista 'linhas_matriz'.
    """
    assinaturas_colunas = {
        "produto",
        "vlr. liquido",
        "vlr liquido",
        "total liquido",
        "data vencimento",
        "data emissao",
        "saldo devedor",
        "valor documento",
        "vendedor",
        "valor do movimento",
        "data recebimento",
    }

    melhor_indice = 0
    maior_pontuacao = 0

    for idx, linha in enumerate(linhas_matriz):
        partes = [normalizar_nome_coluna(c) for c in linha]
        colunas_preenchidas = [p for p in partes if p != ""]
        if len(colunas_preenchidas) < 3:
            continue

        pontuacao = sum(1 for col in colunas_preenchidas if col in assinaturas_colunas)
        if pontuacao > maior_pontuacao:
            maior_pontuacao = pontuacao
            melhor_indice = idx

    return melhor_indice if maior_pontuacao >= 2 else 0


def importar_lancamentos_excel(caminho_xlsx, nome_aba=None):
    """
    Lê e valida um arquivo Excel (.xlsx) de lançamentos financeiros.

    Retorna um dicionário com:
    - 'arquivo': caminho do arquivo
    - 'aba': nome da planilha lida
    - 'tipo_relatorio': 'vendas_produto', 'contas_receber', 'vendas_vendedor' ou 'generico'
    - 'validos': lista de lançamentos validados
    - 'erros': lista de problemas encontrados com número da linha e motivo
    - 'erro_fatal': mensagem caso o arquivo não possa ser aberto/validado
    """
    caminho = Path(caminho_xlsx)
    resultado = {
        "arquivo": str(caminho),
        "aba": nome_aba,
        "tipo_relatorio": "desconhecido",
        "validos": [],
        "erros": [],
        "erro_fatal": None,
    }

    if openpyxl is None:
        resultado["erro_fatal"] = (
            "A biblioteca 'openpyxl' não está instalada. "
            "Instale com o comando: pip install openpyxl"
        )
        return resultado

    if not caminho.exists():
        resultado["erro_fatal"] = f"Arquivo não encontrado: '{caminho}'."
        return resultado

    if not caminho.is_file():
        resultado["erro_fatal"] = f"O caminho informado não é um arquivo: '{caminho}'."
        return resultado

    if caminho.suffix.lower() != ".xlsx":
        resultado["erro_fatal"] = (
            f"Formato inválido '{caminho.suffix}'. "
            "Para arquivos .xls antigos ou .csv, utilize o importador apropriado."
        )
        return resultado

    try:
        # data_only=True lê o valor calculado das células em vez de fórmulas
        workbook = openpyxl.load_workbook(caminho, data_only=True, read_only=True)
    except Exception as exc:
        resultado["erro_fatal"] = f"Não foi possível abrir o arquivo Excel: {exc}"
        return resultado

    try:
        if nome_aba:
            if nome_aba not in workbook.sheetnames:
                resultado["erro_fatal"] = (
                    f"Aba '{nome_aba}' não encontrada. Abas disponíveis: {workbook.sheetnames}"
                )
                return resultado
            planilha = workbook[nome_aba]
        else:
            planilha = workbook.active

        resultado["aba"] = planilha.title

        # Coleta linhas não totalmente vazias
        linhas_nao_vazias = []
        for linha in planilha.iter_rows(values_only=True):
            valores_linha = list(linha)
            if any(v is not None and str(v).strip() != "" for v in valores_linha):
                linhas_nao_vazias.append(valores_linha)

        if not linhas_nao_vazias:
            resultado["erro_fatal"] = "A planilha Excel não contém dados."
            return resultado

        indice_cabecalho = localizar_linha_cabecalho_excel(linhas_nao_vazias)
        cabecalho_bruto = linhas_nao_vazias[indice_cabecalho]

        # Garante nomes únicos de coluna caso haja alguma vazia
        nomes_colunas = []
        for pos, col in enumerate(cabecalho_bruto, start=1):
            texto_col = str(col).strip() if col is not None and str(col).strip() != "" else f"coluna_{pos}"
            nomes_colunas.append(texto_col)

        mapa_colunas = {
            normalizar_nome_coluna(col): col
            for col in nomes_colunas
            if normalizar_nome_coluna(col) != ""
        }

        texto_topo = normalizar_texto(
            "\n".join(
                " ".join(str(c) for c in ln if c is not None)
                for ln in linhas_nao_vazias[: max(indice_cabecalho + 1, 10)]
            )
        )
        tipo_relatorio = identificar_tipo_relatorio(texto_topo, list(mapa_colunas.keys()))
        resultado["tipo_relatorio"] = tipo_relatorio

        # Validação de colunas obrigatórias conforme o relatório
        if tipo_relatorio == "vendas_produto":
            tem_data = any(c in mapa_colunas for c in ["data recebimento", "data"])
            tem_valor = any(c in mapa_colunas for c in ["total liquido", "valor"])
        elif tipo_relatorio == "contas_receber":
            tem_data = any(c in mapa_colunas for c in ["data vencimento", "data venc", "data emissao", "data"])
            tem_valor = any(c in mapa_colunas for c in ["valor liquido", "saldo devedor", "valor documento", "valor"])
        elif tipo_relatorio == "vendas_vendedor":
            tem_data = any(
                c in mapa_colunas
                for c in ["data/hora fechamento", "data/hora recebimento", "data fechamento", "data recebimento", "data"]
            )
            tem_valor = any(
                c in mapa_colunas
                for c in ["vlr. liquido", "vlr liquido", "valor liquido", "valor do movimento", "valor"]
            )
        else:
            tem_data = any(c in mapa_colunas for c in ["data", "data lancamento", "data_lancamento"])
            tem_valor = any(c in mapa_colunas for c in ["vlr. liquido", "valor liquido", "valor", "valor (r$)", "quantia"])

        if not tem_data or not tem_valor:
            faltantes = []
            if not tem_data:
                faltantes.append("data")
            if not tem_valor:
                faltantes.append("valor líquido")
            resultado["erro_fatal"] = (
                f"Colunas obrigatórias ausentes para o relatório '{tipo_relatorio}': {', '.join(faltantes)}. "
                f"Colunas encontradas: {nomes_colunas}"
            )
            return resultado

        linhas_dados = linhas_nao_vazias[indice_cabecalho + 1 :]
        for offset, valores_linha in enumerate(linhas_dados, start=2):
            linha_dict = {}
            for idx_col, nome_col in enumerate(nomes_colunas):
                linha_dict[nome_col] = valores_linha[idx_col] if idx_col < len(valores_linha) else None

            data_bruta, descricao_bruta, categoria_bruta, valor_bruto, tipo_documento = extrair_campos_por_relatorio(
                tipo_relatorio, linha_dict, mapa_colunas
            )

            # Ignora linhas de resumo/rodapé que não tenham data nem valor
            if (data_bruta is None or str(data_bruta).strip() == "") and (
                valor_bruto is None or str(valor_bruto).strip() == ""
            ):
                continue

            data_convertida, erro_data = converter_data(data_bruta)
            valor_decimal, erro_valor = converter_valor_br(valor_bruto)

            descricao_limpa = str(descricao_bruta).strip() if descricao_bruta is not None else ""
            if descricao_limpa == "":
                descricao_limpa = "Sem descrição"

            categoria_limpa = (
                str(categoria_bruta).strip()
                if categoria_bruta is not None and str(categoria_bruta).strip() != ""
                else "Não categorizada"
            )

            numero_linha_exibicao = indice_cabecalho + offset

            motivos_erro = []
            if erro_data:
                motivos_erro.append(f"Data: {erro_data}")
            if erro_valor:
                motivos_erro.append(f"Valor: {erro_valor}")

            if motivos_erro:
                resultado["erros"].append({
                    "linha": numero_linha_exibicao,
                    "tipo_documento": tipo_documento,
                    "motivo": " | ".join(motivos_erro),
                    "dados_originais": linha_dict,
                })
            else:
                resultado["validos"].append({
                    "linha": numero_linha_exibicao,
                    "data": data_convertida,
                    "descricao": descricao_limpa,
                    "categoria": categoria_limpa,
                    "tipo_documento": tipo_documento,
                    "valor": valor_decimal,
                    "valor_original": valor_bruto,
                })

        return resultado
    finally:
        workbook.close()


def criar_xlsx_exemplo(caminho_xlsx):
    """
    Cria um arquivo .xlsx de exemplo para testar a leitura sem precisar ter um arquivo pronto.
    """
    if openpyxl is None:
        return False

    caminho = Path(caminho_xlsx)
    caminho.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Vendas Vendedor"

    ws.append(["Santri ADM 1.1.5.9 R1", None, None, "Emitido em 09/12/2026 15:43:20"])
    ws.append([])
    ws.append(["Relação de vendas e devoluções - Sintético"])
    ws.append([])
    ws.append(["Tipo", "Id", "Vendedor", "Cliente", "Data/hora fechamento", "Vlr. líquido"])
    ws.append(["PED", "1.402.371", "GARDILSON", "CLIENTE A", "03/12/2026 07:45", "276,50"])
    ws.append(["DEV", "1.403.999", "REBEKA", "CLIENTE B", "03/12/2026 10:15", "150,00"])
    ws.append(["PED", "1.403.500", "NILSON", "CLIENTE C", "35/12/2026 12:00", "400,00"])

    wb.save(caminho)
    wb.close()
    return True


if __name__ == "__main__":
    from parser_financeiro import formatar_valor_br
    from validador_datas import formatar_data_br

    arquivo_teste_xlsx = Path(__file__).resolve().parent.parent / "dados_exemplo" / "lancamentos_exemplo.xlsx"
    criou = criar_xlsx_exemplo(arquivo_teste_xlsx)

    if not criou:
        print("Instale o 'openpyxl' com: pip install openpyxl")
    else:
        resumo = importar_lancamentos_excel(arquivo_teste_xlsx)
        print(f"Arquivo analisado : {resumo['arquivo']} (Aba: {resumo['aba']})")
        print(f"Tipo de relatório : {resumo['tipo_relatorio']}\n")

        if resumo["erro_fatal"]:
            print(f"ERRO FATAL: {resumo['erro_fatal']}")
        else:
            print(f"Lançamentos válidos ({len(resumo['validos'])}):")
            for item in resumo["validos"]:
                print(
                    f"  - Linha {item['linha']} [{item['tipo_documento']}]: {formatar_data_br(item['data'])} | "
                    f"{item['descricao']} [{item['categoria']}] -> "
                    f"{formatar_valor_br(item['valor'])}"
                )

            print(f"\nLinhas com problema ({len(resumo['erros'])}):")
            for err in resumo["erros"]:
                print(f"  - Linha {err['linha']} [{err['tipo_documento']}]: {err['motivo']}")