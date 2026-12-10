import unicodedata


def normalizar_texto_comparacao(texto):
    """
    Padroniza um texto apenas para comparação de similaridade:
    - remove acentos (ex.: 'Alimentação' -> 'alimentacao')
    - converte para minúsculas
    - remove espaços extras nas pontas e múltiplos espaços internos
    """
    if texto is None:
        return ""

    texto_sem_acentos = "".join(
        caractere
        for caractere in unicodedata.normalize("NFD", str(texto))
        if unicodedata.category(caractere) != "Mn"
    )
    return " ".join(texto_sem_acentos.lower().strip().split())


def detectar_possiveis_duplicatas(lancamentos_validos):
    """
    Recebe a lista de lançamentos válidos (gerada por importar_lancamentos_csv)
    e identifica possíveis duplicidades.

    Critério principal:
    - Mesma data ('data')
    - Mesmo valor exato em Decimal ('valor')
    - Mesma descrição normalizada ('descricao')

    Retorna um dicionário com:
    - 'lancamentos': lista original preservada, com o campo 'possivel_duplicata' (True/False)
    - 'suspeitas': lista detalhada de pares/ocorrências suspeitas encontradas
    """
    lancamentos_preservados = []
    suspeitas = []

    # Guarda o primeiro lançamento visto para cada chave (data, valor, descricao_normalizada)
    primeira_ocorrencia_por_chave = {}

    for item in lancamentos_validos:
        copia_item = dict(item)
        copia_item["possivel_duplicata"] = False

        chave = (
            item["data"],
            item["valor"],
            normalizar_texto_comparacao(item["descricao"]),
        )

        if chave in primeira_ocorrencia_por_chave:
            original_ref = primeira_ocorrencia_por_chave[chave]
            copia_item["possivel_duplicata"] = True

            suspeitas.append({
                "linha_atual": item["linha"],
                "linha_referencia": original_ref["linha"],
                "data": item["data"],
                "descricao": item["descricao"],
                "valor": item["valor"],
                "motivo": (
                    f"Mesma data, valor e descrição da linha {original_ref['linha']}"
                ),
            })
        else:
            primeira_ocorrencia_por_chave[chave] = item

        lancamentos_preservados.append(copia_item)

    return {
        "lancamentos": lancamentos_preservados,
        "suspeitas": respeita_lista_se_vazia(suspeitas),
    }


def respeita_lista_se_vazia(lista):
    """
    Função auxiliar explícita para garantir retorno de lista limpa.
    """
    return lista if lista is not None else []


if __name__ == "__main__":
    from decimal import Decimal
    from datetime import date
    from parser_financeiro import formatar_valor_br
    from validador_datas import formatar_data_br

    dados_teste = [
        {
            "linha": 2,
            "data": date(2026, 3, 12),
            "descricao": "Supermercado",
            "categoria": "Alimentação",
            "valor": Decimal("-320.45"),
            "valor_original": "-R$ 320,45",
        },
        {
            "linha": 3,
            "data": date(2026, 3, 15),
            "descricao": "Conta de Luz",
            "categoria": "Moradia",
            "valor": Decimal("-185.90"),
            "valor_original": "-185,90",
        },
        {
            "linha": 4,
            "data": date(2026, 3, 12),
            "descricao": "  supermercado ",
            "categoria": "Alimentação",
            "valor": Decimal("-320.45"),
            "valor_original": "-320,45",
        },
    ]

    resultado = detectar_possiveis_duplicatas(dados_teste)

    print("=== Teste de detecção de possíveis duplicatas ===\n")
    print(f"Total de lançamentos analisados: {len(resultado['lancamentos'])}")
    print(f"Possíveis duplicatas encontradas: {len(resultado['suspeitas'])}\n")

    for susp in resultado["suspeitas"]:
        print(
            f"  [SUSPEITA] Linha {susp['linha_atual']} x Linha {susp['linha_referencia']}: "
            f"{formatar_data_br(susp['data'])} | {susp['descricao']} | "
            f"{formatar_valor_br(susp['valor'])} -> {susp['motivo']}"
        )