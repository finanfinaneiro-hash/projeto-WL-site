import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from calculos_financeiros import calcular_indicadores_financeiros
from detector_duplicatas import detectar_possiveis_duplicatas
from importador_csv import importar_lancamentos_csv
from parser_financeiro import formatar_valor_br
from validador_datas import formatar_data_br


def converter_para_json_seguro(obj):
    """
    Converte tipos do Python (como Decimal, date, datetime e Path)
    para tipos nativos compatíveis com JSON (str, float ou string formatada).

    Aqui preservamos valores numéricos em formato string decimal exato
    (ex.: '1250.50') junto com versão formatada em R$, evitando perda
    de precisão de ponto flutuante no JSON.
    """
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {chave: converter_para_json_seguro(valor) for chave, valor in obj.items()}
    if isinstance(obj, list):
        return [converter_para_json_seguro(item) for item in obj]
    if isinstance(obj, tuple):
        return [converter_para_json_seguro(item) for item in obj]
    return obj


def enriquecer_lancamentos_para_exibicao(lancamentos):
    """
    Adiciona campos prontos para exibição (data_formatada e valor_formatado)
    sem apagar os campos originais ('data', 'valor', 'valor_original').
    """
    enriquecidos = []
    for item in lancamentos:
        copia = dict(item)
        copia["data_formatada"] = formatar_data_br(item.get("data"))
        copia["valor_formatado"] = formatar_valor_br(item.get("valor"))
        enriquecidos.append(copia)
    return enriquecidos


def processar_relatorio_csv(caminho_csv, salvar_json=False, caminho_json=None):
    """
    Executa o fluxo completo de processamento de um arquivo CSV:
    1. Importa e valida o CSV.
    2. Detecta possíveis duplicatas nos lançamentos válidos.
    3. Calcula os indicadores financeiros.
    4. Opcionalmente salva um arquivo JSON com o resumo processado.

    Retorna um dicionário consolidado com o resultado completo.
    """
    importacao = importar_lancamentos_csv(caminho_csv)

    if importacao["erro_fatal"]:
        return {
            "sucesso": False,
            "erro_fatal": importacao["erro_fatal"],
            "arquivo": importacao["arquivo"],
            "tipo_relatorio": importacao["tipo_relatorio"],
            "lancamentos": [],
            "erros": [],
            "duplicatas": [],
            "indicadores": None,
            "arquivo_json": None,
        }

    duplicatas_res = detectar_possiveis_duplicatas(importacao["validos"])
    lancamentos_com_duplicatas = duplicatas_res["lancamentos"]
    suspeitas_duplicatas = duplicatas_res["suspeitas"]

    indicadores = calcular_indicadores_financeiros(lancamentos_com_duplicatas)
    lancamentos_exibicao = enriquecer_lancamentos_para_exibicao(lancamentos_com_duplicatas)

    # Formata valores principais para exibição rápida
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

    resultado_final = {
        "sucesso": True,
        "erro_fatal": None,
        "arquivo": importacao["arquivo"],
        "tipo_relatorio": importacao["tipo_relatorio"],
        "lancamentos": lancamentos_exibicao,
        "erros": importacao["erros"],
        "duplicatas": suspeitas_duplicatas,
        "indicadores": indicadores_exibicao,
        "arquivo_json": None,
    }

    if salvar_json:
        destino_json = (
            Path(caminho_json)
            if caminho_json is not None
            else Path(__file__).resolve().parent.parent / "dados_exemplo" / "ultimo_processamento.json"
        )
        destino_json.parent.mkdir(parents=True, exist_ok=True)
        dados_json = converter_para_json_seguro(resultado_final)
        with open(destino_json, mode="w", encoding="utf-8") as f:
            json.dump(dados_json, f, ensure_ascii=False, indent=2)
        resultado_final["arquivo_json"] = str(destino_json)

    return resultado_final


if __name__ == "__main__":
    arquivo_exemplo = Path(__file__).resolve().parent.parent / "dados_exemplo" / "lancamentos_exemplo.csv"
    resumo = processar_relatorio_csv(arquivo_exemplo, salvar_json=True)

    print("=== Processamento completo do relatório ===\n")
    if not resumo["sucesso"]:
        print(f"Falha: {resumo['erro_fatal']}")
    else:
        fmt = resumo["indicadores"]["formatados"]
        print(f"Arquivo           : {resumo['arquivo']}")
        print(f"Tipo de relatório : {resumo['tipo_relatorio']}")
        print(f"Lançamentos válidos: {len(resumo['lancamentos'])}")
        print(f"Linhas com erro   : {len(resumo['erros'])}")
        print(f"Possíveis duplic. : {len(resumo['duplicatas'])}\n")

        print("--- Indicadores ---")
        print(f"Receitas      : {fmt['total_receitas']}")
        print(f"Devoluções    : {fmt['total_devolucoes']}")
        print(f"Receita Líquida: {fmt['receita_liquida']}")
        print(f"Despesas      : {fmt['total_despesas']}")
        print(f"Saldo Líquido : {fmt['saldo_liquido']}")
        print(f"\nJSON salvo em : {resumo['arquivo_json']}")