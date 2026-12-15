import re

HEX_SEPARATORS_RE = re.compile(r"[\s:\-_.]")
HEX_CHARS_RE = re.compile(r"^[0-9A-F]+$")
DIGITS_ONLY_RE = re.compile(r"^[0-9]+$")


def normalize_card_uid(raw_uid: str) -> str:
    """
    Normaliza UIDs de cartões RFID 125 kHz (EM4100) para um formato canônico
    hexadecimal uppercase consistente.

    Regras de convergência EM4100:
    1. Remove prefixos comuns ('0x', 'UID:', '#') e separadores (':', '-', '_', espaço).
    2. Se o valor limpo contiver apenas dígitos decimais e representar um número
        típico Wiegand-32 / ABA decimal impresso no verso do cartão EM4100 (<= 4294967295,
       ex.: '0005432198' ou '5432198'), converte para HEX uppercase de 8 caracteres
       (4 bytes big-endian, ex.: '0052E386'), para que leitores USB teclado decimal e
       leitores TCP/Wiegand hexadecimais produzam exatamente o mesmo UID!
    3. Se for um decimal maior de 40 bits (<= 1099511627775, 5 bytes EM4100 completo),
       converte para HEX uppercase de 10 caracteres.
    4. Se contiver letras hexadecimais (A-F) ou prefixo explícito '0x':
       - Se tiver até 8 dígitos hex, faz zero-pad para 8 caracteres (ou 10 se tiver 9-10).
    """
    if not raw_uid or not raw_uid.strip():
        raise ValueError("Card UID não pode ser vazio.")

    cleaned = raw_uid.strip()
    is_explicit_hex = cleaned.lower().startswith("0x")
    if is_explicit_hex:
        cleaned = cleaned[2:]
    elif cleaned.upper().startswith("UID"):
        cleaned = cleaned[3:]

    cleaned = cleaned.lstrip("#")
    cleaned = HEX_SEPARATORS_RE.sub("", cleaned).upper()

    if not cleaned:
        raise ValueError("Card UID inválido após limpeza.")

    if not HEX_CHARS_RE.match(cleaned):
        raise ValueError(
            f"Card UID '{raw_uid}' contém caracteres inválidos para RFID EM4100."
        )

    if not is_explicit_hex and DIGITS_ONLY_RE.match(cleaned):
        numeric_val = int(cleaned, 10)
        if numeric_val == 0:
            raise ValueError("Card UID zerado é inválido.")
        # Cartões EM4100 impressos com código decimal de 10 dígitos (32-bit ID: 0..4294967295)
        if len(cleaned) <= 10 and numeric_val <= 0xFFFFFFFF:
            return f"{numeric_val:08X}"
        # Cartões EM4100 decimais de 40 bits (facility + ID completo)
        if numeric_val <= 0xFFFFFFFFFF:
            return f"{numeric_val:010X}"

    # Tratamento Hexadecimal explícito ou contendo [A-F]
    if set(cleaned) == {"0"}:
        raise ValueError("Card UID zerado é inválido.")

    # Se tiver 10 chars hex (1 byte customer/version + 4 bytes data ID),
    # mantemos os 8 dígitos finais se os 2 primeiros forem '00', ou 10 chars caso contrário.
    if len(cleaned) <= 8:
        return cleaned.zfill(8)
    if len(cleaned) <= 10:
        padded = cleaned.zfill(10)
        if padded.startswith("00"):
            return padded[2:]
        return padded

    return cleaned
