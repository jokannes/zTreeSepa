import csv
import io
from decimal import Decimal, ROUND_HALF_UP
from utils import SepaClean, NeedsReview, BuildAddress
from schwifty import IBAN
from tkinter import messagebox

# Address columns of the zTree 6 v80+ address form, mapped to the keys BuildAddress expects
V80_ADDRESS_COLUMNS = {
    "street_name": "adress",
    "building_number": "houseNumber",
    "postcode": "zipCode",
    "town": "location",
    "country": "country",
}

def ParseFile(file_content, require_address=False):
    valid_rows = []
    discarded_rows = []
    review_rows = []
    address_changes = []
    f = io.StringIO(file_content)
    reader = csv.DictReader(f, delimiter='\t')
    if reader.fieldnames is None:
        raise ValueError("The payment file is empty.")
    rows = list(reader)

    def field(row, column):
        return (row.get(column) or "").strip()

    old_format = 'adress' not in reader.fieldnames

    # zTree 6 v80+ has a dedicated IBAN column; 'adress' then holds the street instead of the IBAN
    iban_column = (not old_format and 'IBAN' in reader.fieldnames
                   and any(field(row, 'IBAN') for row in rows))

    if require_address:
        if not iban_column:
            raise ValueError(
                "Structured addresses are required (Settings > Structured addresses), but this "
                "payment file contains no address fields. Addresses can only be read from payment "
                "files of zTree 6 v80 or later with an address form that collects them.")
        if not any(field(row, column) for row in rows for column in V80_ADDRESS_COLUMNS.values()):
            raise ValueError(
                "Structured addresses are required (Settings > Structured addresses), but no "
                "payee in this payment file has an address. Collect the addresses in the zTree "
                "address form or turn off the setting.")

    for row in rows:
        name = None
        iban_raw = None
        try:

            # Different logic for older ztree versions with differently structured payment file
            if old_format:

                # Skip rows that don't contain payee info (in files from zTree versions <6 it might otherwise try to strip other rows that are NoneType)
                if not row.get('Name') or not row.get('Profit') or not row.get('Computer'):
                    continue
                name_iban, raw_name = row['Name'].split(',', 1)
                name = SepaClean(raw_name)
                iban_raw = name_iban.strip().replace(" ", "")
                amount = Decimal(row['Profit'].strip().replace(',', '.'))

            # Logic for zTree versions 5 and above (combo-pay file); IBAN in 'adress' before v80, in 'IBAN' from v80
            else:
                iban_source = 'IBAN' if iban_column else 'adress'

                # Skip rows that don't contain payee info (in files from zTree versions <6 it might otherwise try to strip other rows that are NoneType)
                if not row.get(iban_source) or not row.get('Payment'):
                    continue
                first = row.get('firstName', '').strip()
                last = row.get('lastName', '').strip()
                raw_name = f"{first} {last}"
                name = SepaClean(raw_name)
                iban_raw = row.get(iban_source, '').strip().replace(" ", "").upper()
                amount = Decimal(row['Payment'].strip().replace(',', '.'))

            amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            iban_obj = IBAN(iban_raw)
            entry = {"name": name, "iban": str(iban_obj), "amount": amount, "bic": getattr(iban_obj, "bic", None)}

            if require_address:
                raw_address = {key: field(row, column) for key, column in V80_ADDRESS_COLUMNS.items()}
                address, changes, error = BuildAddress(raw_address)
                if error:
                    discarded_rows.append({"name": name, "iban": str(iban_obj), "reason": error})
                    continue
                entry["address"] = address
                address_changes.extend(changes)

            valid_rows.append(entry)
            if NeedsReview(raw_name, name):
                review_rows.append({"raw": raw_name.strip(), "name": name})
        except Exception:
            # name/iban_raw may not have been set yet when the error occurred -
            # fall back to the raw fields so the warning still identifies the row
            if name is None:
                name = (row.get('Name')
                        or f"{row.get('firstName') or ''} {row.get('lastName') or ''}".strip()
                        or "<unknown>")
            discarded_rows.append({"name": name, "iban": iban_raw or "<unknown>"})

    if discarded_rows:
        discard_info = "\n".join(f"{r['name']} | IBAN: {r['iban']}" + (f" | Address: {r['reason']}" if r.get("reason") else "")
                                 for r in discarded_rows)
        reasons = ("invalid IBANs, incomplete addresses or parsing errors"
                   if any(r.get("reason") for r in discarded_rows) else "invalid IBANs or parsing errors")
        messagebox.showwarning(
            "Invalid or Skipped Rows",
            f"{len(discarded_rows)} rows were discarded due to {reasons}:\n\n{discard_info}"
        )

    if review_rows:
        review_info = "\n".join(f"{r['raw']}  ->  {r['name']}" for r in review_rows)
        messagebox.showwarning(
            "Please Check Names",
            f"{len(review_rows)} names had to be changed because they contain characters "
            "not compatible with SEPA. Check payment file entries before "
            "transferring to the bank and change manually if needed"
            f":\n\n{review_info}"
        )

    if address_changes:
        changes_info = "\n".join(f"{raw}  ->  {cleaned}" for raw, cleaned in address_changes)
        messagebox.showwarning(
            "Please Check Addresses",
            f"{len(address_changes)} address fields had to be changed because they contain characters "
            "not compatible with SEPA or are too long. Check payment file entries before "
            "transferring to the bank and change manually if needed"
            f":\n\n{changes_info}"
        )

    return valid_rows
