from datetime import date, datetime


FORMATOS_DATA_SUPORTADOS = [
    "%d/%m/%Y",  # Ex.: 25/03/2026
    "%Y-%m-%d",  # Ex.: 2026-03-25
    "%d-%m-%Y",  # Ex.: 25-03-2026
    "%d/%m/%y",  # Ex.: 25/03/26
    "%Y/%m/%d",  # Ex.: 2026/03/25
]


def converter_data(data_bruta):
    """Conversor de data"""
    if data_bruta is None:
        return None, "Data nula ou vazia."

    if isinstance(data_bruta, datetime):
        return data_bruta.date(), None

    if isinstance(data_bruta, date):
        return data_bruta, None

    texto = str(data_bruta).strip()

    if texto == "":
        return None, "Data em branco."
    
    if " " in texto:
        texto = texto.split(" ")[0].strip()

    for formato in FORMATOS_DATA_SUPORTADOS:

        try:
            data_objeto = datetime.strptime(texto, formato).date()
            return data_objeto, None
        except ValueError:
            continue

    return None, f"Formato ou data inválida: '{data_bruta}'"

def formatar_data_br(data_obj):
    """Formata para o padrão brasileiro"""
    if not isinstance(data_obj, date):
        return ""
    return data_obj.strftime("%d/%m/%Y")

if __name__ == "__main__":
    exemplos_datas = [
        "25/03/2026",
        "2026-03-25",
        "25/03/26",
        "25/03/2026 09:15:00",
        "31/02/2026",  # Data inexistente (fevereiro não tem 31 dias)
        "",
        None,
        "sem data",
    ]
    print("=== Teste de validação e conversão de datas ===\n")
    
    for item in exemplos_datas:
        data_ok, erro = converter_data(item)
        if erro:
            print(f"Entrada: {repr(item):22} -> ERRO: {erro}")
        else:
            print(f"Entrada: {repr(item):22} -> Data ISO: {data_ok} | BR: {formatar_data_br(data_ok)}")       