from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP


CENTAVOS = Decimal("0.01")
CEM = Decimal("100")


def arredondar_duas_casas(valor):
    """
    Arredonda um valor Decimal para duas casas decimais usando ROUND_HALF_UP
    (padrão financeiro tradicional: 0,005 arredonda para cima em magnitude).
    """
    if not isinstance(valor, Decimal):
        valor = Decimal(str(valor))
    return valor.quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def calcular_percentual(parte, total):
    """
    Calcula (parte / total) * 100 usando Decimal.
    Se o total for zero, retorna Decimal('0.00') para evitar divisão por zero.
    """
    if total is None or total == Decimal("0"):
        return Decimal("0.00")
    percentual = (parte / total) * CEM
    return arredondar_duas_casas(percentual)


def calcular_indicadores_financeiros(lancamentos):
    """
    Recebe uma lista de dicionários de lançamentos (cada um contendo ao menos
    'data', 'categoria' e 'valor' como Decimal; opcionalmente 'tipo_documento').

    Como o sistema trata cada lançamento:
    - tipo_documento == 'DEV': devolução (mesmo que venha com número positivo no relatório,
      é contabilizada como devolução e reduz a receita líquida / saldo).
    - valor > 0 (e não 'DEV'): receita / entrada.
    - valor < 0 (e não 'DEV'): despesa / saída (acumulada como valor positivo em despesas).
    - valor == 0: lançamento neutro (contabilizado na contagem).

    Retorna um dicionário com totais, devoluções, receita líquida, médias,
    resumo por categoria e resumo por mês.
    """
    total_receitas = Decimal("0.00")
    total_devolucoes = Decimal("0.00")
    total_despesas = Decimal("0.00")
    quantidade_receitas = 0
    quantidade_devolucoes = 0
    quantidade_despesas = 0

    por_categoria = defaultdict(lambda: {
        "receitas": Decimal("0.00"),
        "devolucoes": Decimal("0.00"),
        "despesas": Decimal("0.00"),
        "saldo": Decimal("0.00"),
        "quantidade": 0,
        "percentual_despesas": Decimal("0.00"),
    })

    por_mes = defaultdict(lambda: {
        "mes": "",
        "receitas": Decimal("0.00"),
        "devolucoes": Decimal("0.00"),
        "despesas": Decimal("0.00"),
        "saldo": Decimal("0.00"),
        "quantidade": 0,
    })

    for item in lancamentos:
        valor = item["valor"]
        if not isinstance(valor, Decimal):
            valor = Decimal(str(valor))

        categoria = item.get("categoria") or "Não categorizada"
        tipo_doc = str(item.get("tipo_documento") or "").strip().upper()
        data_lanc = item["data"]
        chave_mes = f"{data_lanc.year:04d}-{data_lanc.month:02d}"

        cat_dados = por_categoria[categoria]
        cat_dados["quantidade"] += 1

        mes_dados = por_mes[chave_mes]
        mes_dados["mes"] = chave_mes
        mes_dados["quantidade"] += 1

        if tipo_doc == "DEV":
            devolucao_abs = abs(valor)
            total_devolucoes += devolucao_abs
            quantidade_devolucoes += 1
            cat_dados["devolucoes"] += devolucao_abs
            mes_dados["devolucoes"] += devolucao_abs
        elif valor > Decimal("0"):
            total_receitas += valor
            quantidade_receitas += 1
            cat_dados["receitas"] += valor
            mes_dados["receitas"] += valor
        elif valor < Decimal("0"):
            despesa_abs = abs(valor)
            total_despesas += despesa_abs
            quantidade_despesas += 1
            cat_dados["despesas"] += despesa_abs
            mes_dados["despesas"] += despesa_abs

    receita_liquida = total_receitas - total_devolucoes
    saldo_liquido = receita_liquida - total_despesas
    quantidade_total = len(lancamentos)

    media_receita = (
        arredondar_duas_casas(total_receitas / Decimal(quantidade_receitas))
        if quantidade_receitas > 0
        else Decimal("0.00")
    )
    media_devolucao = (
        arredondar_duas_casas(total_devolucoes / Decimal(quantidade_devolucoes))
        if quantidade_devolucoes > 0
        else Decimal("0.00")
    )
    media_despesa = (
        arredondar_duas_casas(total_despesas / Decimal(quantidade_despesas))
        if quantidade_despesas > 0
        else Decimal("0.00")
    )

    resumo_categorias = {}
    for categoria, dados in sorted(por_categoria.items()):
        saldo_cat = (dados["receitas"] - dados["devolucoes"]) - dados["despesas"]
        pct_desp = calcular_percentual(dados["despesas"], total_despesas)
        resumo_categorias[categoria] = {
            "receitas": arredondar_duas_casas(dados["receitas"]),
            "devolucoes": arredondar_duas_casas(dados["devolucoes"]),
            "despesas": arredondar_duas_casas(dados["despesas"]),
            "saldo": arredondar_duas_casas(saldo_cat),
            "quantidade": dados["quantidade"],
            "percentual_despesas": pct_desp,
        }

    resumo_meses = []
    for chave_mes in sorted(por_mes.keys()):
        dados = por_mes[chave_mes]
        saldo_mes = (dados["receitas"] - dados["devolucoes"]) - dados["despesas"]
        resumo_meses.append({
            "mes": dados["mes"],
            "receitas": arredondar_duas_casas(dados["receitas"]),
            "devolucoes": arredondar_duas_casas(dados["devolucoes"]),
            "despesas": arredondar_duas_casas(dados["despesas"]),
            "saldo": arredondar_duas_casas(saldo_mes),
            "quantidade": dados["quantidade"],
        })

    return {
        "total_receitas": arredondar_duas_casas(total_receitas),
        "total_devolucoes": arredondar_duas_casas(total_devolucoes),
        "receita_liquida": arredondar_duas_casas(receita_liquida),
        "total_despesas": arredondar_duas_casas(total_despesas),
        "saldo_liquido": arredondar_duas_casas(saldo_liquido),
        "quantidade_lancamentos": quantidade_total,
        "quantidade_receitas": quantidade_receitas,
        "quantidade_devolucoes": quantidade_devolucoes,
        "quantidade_despesas": quantidade_despesas,
        "media_receita": media_receita,
        "media_devolucao": media_devolucao,
        "media_despesa": media_despesa,
        "por_categoria": resumo_categorias,
        "por_mes": resumo_meses,
    }


if __name__ == "__main__":
    from datetime import date
    from parser_financeiro import formatar_valor_br

    lancamentos_teste = [
        {
            "linha": 6,
            "data": date(2026, 12, 3),
            "descricao": "PED | GARDILSON | CLIENTE A",
            "categoria": "Vendedor: GARDILSON",
            "tipo_documento": "PED",
            "valor": Decimal("276.50"),
        },
        {
            "linha": 7,
            "data": date(2026, 12, 3),
            "descricao": "PED | REBEKA | CLIENTE B",
            "categoria": "Vendedor: REBEKA",
            "tipo_documento": "PED",
            "valor": Decimal("1017.54"),
        },
        {
            "linha": 8,
            "data": date(2026, 12, 3),
            "descricao": "DEV | REBEKA | CLIENTE B",
            "categoria": "Vendedor: REBEKA",
            "tipo_documento": "DEV",
            "valor": Decimal("150.00"),
        },
        {
            "linha": 9,
            "data": date(2026, 12, 5),
            "descricao": "Conta de Luz",
            "categoria": "Moradia",
            "tipo_documento": "DESPESA",
            "valor": Decimal("-185.90"),
        },
    ]

    indicadores = calcular_indicadores_financeiros(lancamentos_teste)

    print("=== Teste de cálculos financeiros com DEV ===\n")
    print(f"Total de receitas   : {formatar_valor_br(indicadores['total_receitas'])} ({indicadores['quantidade_receitas']} lanç.)")
    print(f"Total de devoluções : {formatar_valor_br(indicadores['total_devolucoes'])} ({indicadores['quantidade_devolucoes']} lanç.)")
    print(f"Receita líquida     : {formatar_valor_br(indicadores['receita_liquida'])}")
    print(f"Total de despesas   : {formatar_valor_br(indicadores['total_despesas'])} ({indicadores['quantidade_despesas']} lanç.)")
    print(f"Saldo líquido       : {formatar_valor_br(indicadores['saldo_liquido'])}")
    print(f"Média por receita   : {formatar_valor_br(indicadores['media_receita'])}")
    print(f"Média por devolução : {formatar_valor_br(indicadores['media_devolucao'])}")
    print(f"Média por despesa   : {formatar_valor_br(indicadores['media_despesa'])}")

    print("\n--- Resumo por categoria ---")
    for cat, info in indicadores["por_categoria"].items():
        print(
            f"  {cat:22} | Receitas: {formatar_valor_br(info['receitas']):14} | "
            f"Devoluções: {formatar_valor_br(info['devolucoes']):14} | "
            f"Despesas: {formatar_valor_br(info['despesas']):14} | "
            f"Saldo: {formatar_valor_br(info['saldo'])}"
        )