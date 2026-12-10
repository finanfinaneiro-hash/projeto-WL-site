import re
from decimal import Decimal, InvalidOperation


PADRAO_BR_COM_VIRGULA = re.compile(r"^[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+),\d+$")
PADRAO_BR_INTEIRO_MILHAR = re.compile(r"^[+-]?\d{1,3}(?:\.\d{3})+$")
PADRAO_INTERNACIONAL = re.compile(r"^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$")


def converter_valor_br(valor_bruto):
    """
    Converte strings monetárias no formato brasileiro para Decimal exato.
    Exemplos aceitos:
      - 'R$ 1.250,50' -> Decimal('1250.50')
      - ' R$ 1.038.554 ' -> Decimal('1038554.00')
      - '-320,45' ou '- R$ 823,00' -> Decimal('-320.45') / Decimal('-823.00')
      - '105,45' -> Decimal('105.45')
      - int ou float já numérico vindo de planilha Excel

    Retorna uma tupla (Decimal | None, mensagem_erro | None).
    """
    if valor_bruto is None:
        return None, "Valor ausente."

    if isinstance(valor_bruto, Decimal):
        return valor_bruto, None

    if isinstance(valor_bruto, (int, float)) and not isinstance(valor_bruto, bool):
        try:
            return Decimal(str(valor_bruto)), None
        except InvalidOperation:
            return None, f"Valor numérico inválido: '{valor_bruto}'."

    texto = str(valor_bruto).strip()
    if texto == "":
        return None, "Valor vazio."

    # Remove símbolo R$ e espaços internos (ex.: '- R$ 823,00' -> '-823,00')
    limpo = texto.replace("R$", "").replace("r$", "").replace(" ", "")
    if limpo == "":
        return None, f"Formato monetário inválido: '{valor_bruto}'."

    try:
        if PADRAO_BR_COM_VIRGULA.match(limpo):
            normalizado = limpo.replace(".", "").replace(",", ".")
            return Decimal(normalizado), None

        if PADRAO_BR_INTEIRO_MILHAR.match(limpo):
            normalizado = limpo.replace(".", "")
            return Decimal(normalizado), None

        if PADRAO_INTERNACIONAL.match(limpo):
            normalizado = limpo.replace(",", "")
            return Decimal(normalizado), None

        return None, f"Formato monetário inválido: '{valor_bruto}'."
    except InvalidOperation:
        return None, f"Não foi possível converter o valor: '{valor_bruto}'."


def formatar_valor_br(valor_decimal):
    """
    Formata um Decimal para exibição no padrão brasileiro: 'R$ 1.250,50' ou '-R$ 320,45'.
    """
    if valor_decimal is None:
        return "R$ 0,00"

    if not isinstance(valor_decimal, Decimal):
        valor_decimal = Decimal(str(valor_decimal))

    negativo = valor_decimal < Decimal("0")
    valor_abs = abs(valor_decimal).quantize(Decimal("0.01"))

    parte_inteira, parte_decimal = f"{valor_abs:.2f}".split(".")
    inteira_com_pontos = f"{int(parte_inteira):,}".replace(",", ".")
    prefixo = "-R$ " if negativo else "R$ "
    return f"{prefixo}{inteira_com_pontos},{parte_decimal}"


if __name__ == "__main__":
    exemplos = [
        "R$ 1.250,50",
        " R$ 1.038.554 ",
        "- R$ 823,00",
        "42,72",
        "texto_invalido",
    ]
    for ex in exemplos:
        val, err = converter_valor_br(ex)
        print(f"{repr(ex):20} -> valor={val} | formatado={formatar_valor_br(val) if val is not None else '-'} | erro={err}")