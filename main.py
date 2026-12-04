# -*- coding: utf-8 -*-
"""
Created on Wed Jul 9 16:22:28 2025

zTree payment file to SEPA XML converter

@author: Johannes
"""


# Version info
version = "0.11.0"
version_date = "4 December 2026"
github_link = "https://github.com/jokannes/zTreeSepa"


# Packages
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import os
import sys
import tempfile
import datetime, uuid
import webbrowser
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from schwifty import IBAN, BIC
from sepaxml import SepaTransfer


# Import own functions
from utils import NoUmlauts, SepaClean, DecodeFile, BuildAddress, FormatAddress
from settings import LoadSettings, SaveSettings, DEFAULT_SCHEMA, SUPPORTED_SCHEMAS
from pdf import MakePDF
from parse import ParseFile
from archive import MakeZip


# Get correct working directory
if getattr(sys, 'frozen', False):
    # Running as exe
    app_path = os.path.dirname(sys.executable)
else:
    # Running as script
    app_path = os.path.dirname(os.path.abspath(__file__))


# Load settings (initiating party info and payment format are here)
settings_file = os.path.join(app_path, "settings.json")
settings = LoadSettings(settings_file)


# Function for reading a .pay file
def ImportFile(payer_name, payer_iban, payer_bic, currency, reference, reference_placeholder, experiment, experiment_placeholder):
    payer_name = SepaClean(payer_name)
    payer_iban = payer_iban.strip().replace(" ", "")
    payer_bic = payer_bic.strip()
    currency = currency.strip().upper()
    reference = reference.get().strip()
    experiment = experiment.get().strip()

    if (not payer_name or not payer_iban or not currency or
        not reference or reference == reference_placeholder or
        not experiment or experiment == experiment_placeholder):
        messagebox.showwarning("Missing Info", "Please fill in all required fields, including Reference and Experiment Name.")
        return

    try:
        IBAN(payer_iban)
    except Exception:
        messagebox.showerror("Invalid IBAN", "Payer IBAN is not valid.")
        return

    file_path = filedialog.askopenfilename(filetypes=[("Import payment file", "*.pay")])
    if not file_path:
        return

    try:
        raw_file = DecodeFile(file_path)
        rows = ParseFile(raw_file, require_address=structured_address)

        if not rows:
            messagebox.showwarning("No Valid Payments", "No valid payment entries were found.")
            return

        rows.sort(key=lambda r: r["name"].lower())
        FileView(rows, {
            "name": payer_name,
            "IBAN": payer_iban,
            "BIC": payer_bic,
            "batch": True,
            # "domestic": True, # This seems to be required in CH (but ZKB accepts it without?), not sure if adding this will break things in DE
            "currency": currency,
            "reference": SepaClean(reference),
            "experiment": experiment,
            "structured_address": structured_address
        })
    except Exception as e:
        messagebox.showerror("Error", str(e))


# Yes/No prompt asking whether to print the regular (non-anonymous) payment PDF. Built as a custom Toplevel rather than messagebox.askyesno so it carries no system question-mark icon. Returns True if the user chose Yes.
def AskPrintOption(parent):
    dialog = tk.Toplevel(parent)
    dialog.title("Print PDF")
    dialog.transient(parent)
    dialog.resizable(False, False)
    dialog.grab_set()

    state = {"yes": False}

    tk.Label(
        dialog,
        text="Print PDF?\n\nIt will be sent to the default printer with no further confirmation.",
        justify="left"
    ).grid(row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(14, 10))

    def on_yes():
        state["yes"] = True
        dialog.destroy()

    def on_no():
        dialog.destroy()

    btn_frame = tk.Frame(dialog)
    btn_frame.grid(row=1, column=0, columnspan=2, pady=(0, 12))
    tk.Button(btn_frame, text="Yes", width=10, command=on_yes).grid(row=0, column=0, padx=6)
    tk.Button(btn_frame, text="No", width=10, command=on_no).grid(row=0, column=1, padx=6)

    dialog.protocol("WM_DELETE_WINDOW", on_no)

    # Center over the parent window rather than the top-left corner.
    dialog.update_idletasks()
    dw, dh = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
    x = parent.winfo_rootx() + (parent.winfo_width() - dw) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - dh) // 2
    dialog.geometry(f"+{x}+{y}")

    parent.wait_window(dialog)
    return state["yes"]


# Modal dialog asking whether to zip the generated files and, optionally,
# encrypt the zip with a password. Returns a dict: {"zip", "encrypt", "password"}.
# The password is never stored anywhere; it lives only in the returned dict for
# the duration of the export.
def AskZipOptions(parent):
    dialog = tk.Toplevel(parent)
    dialog.title("Zip Options")
    dialog.transient(parent)
    dialog.resizable(False, False)
    dialog.grab_set()

    result = {"zip": False, "encrypt": False, "password": None}
    state = {"ok": False}  # distinguishes OK from cancel/close

    zip_var = tk.BooleanVar(value=False)
    encrypt_var = tk.BooleanVar(value=False)

    zip_check = tk.Checkbutton(dialog, text="Do you want to zip the generated files?", variable=zip_var)
    encrypt_check = tk.Checkbutton(dialog, text="Do you want to encrypt the zip file?", variable=encrypt_var)
    password_label = tk.Label(dialog, text="Zip password:")
    password_entry = tk.Entry(dialog)  # shown in clear text by request

    # Encryption is only selectable once zipping is chosen; the password field
    # is only active once encryption is chosen. Disabled controls are reset so
    # no stale selection or password can leak through.
    def update_states():
        if zip_var.get():
            encrypt_check.config(state="normal")
        else:
            encrypt_var.set(False)
            encrypt_check.config(state="disabled")
        if zip_var.get() and encrypt_var.get():
            password_entry.config(state="normal")
        else:
            password_entry.delete(0, tk.END)
            password_entry.config(state="disabled")

    zip_check.config(command=update_states)
    encrypt_check.config(command=update_states)

    zip_check.grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(12, 4))
    encrypt_check.grid(row=1, column=0, columnspan=2, sticky="w", padx=(34, 10), pady=4)
    password_label.grid(row=2, column=0, sticky="e", padx=(34, 4), pady=(4, 12))
    password_entry.grid(row=2, column=1, sticky="w", padx=(0, 10), pady=(4, 12))

    def on_ok():
        if zip_var.get() and encrypt_var.get() and not password_entry.get():
            messagebox.showwarning("Password Required",
                                   "Please enter a password or turn off encryption.",
                                   parent=dialog)
            return
        result["zip"] = zip_var.get()
        result["encrypt"] = encrypt_var.get()
        result["password"] = password_entry.get() if (zip_var.get() and encrypt_var.get()) else None
        state["ok"] = True
        dialog.destroy()

    def on_cancel():
        # Leave state["ok"] False so the caller knows to discard the output.
        dialog.destroy()

    btn_frame = tk.Frame(dialog)
    btn_frame.grid(row=3, column=0, columnspan=2, pady=(0, 12))
    tk.Button(btn_frame, text="OK", width=10, command=on_ok).grid(row=0, column=0, padx=6)
    tk.Button(btn_frame, text="Cancel", width=10, command=on_cancel).grid(row=0, column=1, padx=6)

    dialog.protocol("WM_DELETE_WINDOW", on_cancel)

    update_states()  # apply the initial greyed-out states

    # Center the dialog over the parent window rather than the top-left corner.
    dialog.update_idletasks()
    dw, dh = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
    x = parent.winfo_rootx() + (parent.winfo_width() - dw) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - dh) // 2
    dialog.geometry(f"+{x}+{y}")

    parent.wait_window(dialog)
    return result if state["ok"] else None


# Warning shown at the top of every dialog in the Settings menu.
SETTINGS_WARNING = ("Changing these can lead to invalid payment files, and to the bank "
                    "rejecting these payments. Only proceed if you know what you're doing.")


# Centre a dialog over its parent window rather than the top-left corner of the screen (same approach as in AskPrintOption/AskZipOptions).
def CenterOverParent(dialog, parent):
    dialog.update_idletasks()
    dw, dh = dialog.winfo_reqwidth(), dialog.winfo_reqheight()
    x = parent.winfo_rootx() + (parent.winfo_width() - dw) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - dh) // 2
    dialog.geometry(f"+{x}+{y}")


# Red warning label used at the top of the Settings dialogs. wraplength is given in inches ("i") rather than pixels so the line width scales with the DPI awareness set further below.
def SettingsWarningLabel(dialog):
    return tk.Label(dialog, text=SETTINGS_WARNING, fg="#b00000",
                    wraplength="4.5i", justify="left")


# Settings > Payment format: choose the pain schema for the SEPA XML file. The choice is saved to settings.json ("default_schema") and used for all files generated afterwards, including in this session.
def PaymentFormatDialog(parent):
    dialog = tk.Toplevel(parent)
    dialog.title("Payment format")
    dialog.transient(parent)
    dialog.resizable(False, False)
    dialog.grab_set()

    SettingsWarningLabel(dialog).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 10))
    tk.Label(dialog, text="Schema for the bank transfer file:").grid(row=1, column=0, sticky="w", padx=16, pady=(0, 4))

    # One radio button per supported schema, preselecting the one in use
    schema_var = tk.StringVar(value=schema)
    for i, (name, description) in enumerate(SUPPORTED_SCHEMAS.items()):
        tk.Radiobutton(dialog, text=f"{name}  -  {description}", variable=schema_var,
                       value=name, anchor="w").grid(row=2 + i, column=0, sticky="w", padx=(28, 16))

    def on_ok():
        global schema
        new_schema = schema_var.get()
        if new_schema != schema:
            # Save a copy first and only apply it once writing succeeded, so a failed save doesn't leave the app using an unsaved setting
            updated = dict(settings, default_schema=new_schema)
            if not SaveSettings(settings_file, updated):
                return
            settings.update(updated)
            schema = new_schema
        dialog.destroy()

    btn_frame = tk.Frame(dialog)
    btn_frame.grid(row=2 + len(SUPPORTED_SCHEMAS), column=0, pady=12)
    tk.Button(btn_frame, text="OK", width=10, command=on_ok).grid(row=0, column=0, padx=6)
    tk.Button(btn_frame, text="Cancel", width=10, command=dialog.destroy).grid(row=0, column=1, padx=6)

    CenterOverParent(dialog, parent)
    parent.wait_window(dialog)


# Settings > Initiating party: edit name, IBAN, BIC and currency of the paying account. Values are validated, saved to settings.json and shown in the main window right away.
def InitiatingPartyDialog(parent):
    dialog = tk.Toplevel(parent)
    dialog.title("Initiating party")
    dialog.transient(parent)
    dialog.resizable(False, False)
    dialog.grab_set()

    SettingsWarningLabel(dialog).grid(row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(14, 10))

    # (label, settings.json key) for each editable field
    fields = [
        ("Name:", "payer_name"),
        ("IBAN:", "payer_iban"),
        ("BIC:", "payer_bic"),
        ("Currency:", "currency"),
    ]
    entries = {}
    for i, (label, key) in enumerate(fields, start=1):
        tk.Label(dialog, text=label).grid(row=i, column=0, sticky="e", padx=(16, 4), pady=4)
        entry = tk.Entry(dialog, width=45)
        entry.insert(0, settings.get(key, ""))
        entry.grid(row=i, column=1, sticky="w", padx=(0, 16), pady=4)
        entries[key] = entry

    tk.Label(dialog, text="If the BIC is left empty, it is looked up from the IBAN.\n"
                          "Currency: three-letter ISO 4217 code, e.g. EUR.",
             fg="gray", justify="left").grid(row=len(fields) + 1, column=0, columnspan=2, sticky="w", padx=16, pady=(4, 0))

    def on_ok():
        global payer_name, payer_iban, payer_bic, currency

        name = entries["payer_name"].get().strip()
        iban_raw = entries["payer_iban"].get().strip().replace(" ", "").upper()
        bic_raw = entries["payer_bic"].get().strip().replace(" ", "").upper()
        currency_raw = entries["currency"].get().strip().upper()

        if not name:
            messagebox.showwarning("Missing Info", "Please enter a name.", parent=dialog)
            return

        try:
            iban_obj = IBAN(iban_raw)
        except Exception:
            messagebox.showerror("Invalid IBAN", "The IBAN is not valid.", parent=dialog)
            return

        # An empty BIC would produce an empty <BICFI/> element, which fails schema validation, so fill it in from the IBAN where possible
        if not bic_raw:
            looked_up = iban_obj.bic
            if looked_up is None:
                messagebox.showwarning("Missing BIC", "The BIC could not be looked up from the IBAN. Please enter it.", parent=dialog)
                return
            bic_raw = str(looked_up)
        try:
            BIC(bic_raw)
        except Exception:
            messagebox.showerror("Invalid BIC", "The BIC is not valid.", parent=dialog)
            return

        if len(currency_raw) != 3 or not currency_raw.isalpha():
            messagebox.showerror("Invalid Currency", "Please enter a three-letter currency code, e.g. EUR.", parent=dialog)
            return

        # Save a copy first and only apply it once writing succeeded
        updated = dict(settings, payer_name=name, payer_iban=str(iban_obj),
                       payer_bic=bic_raw, currency=currency_raw)
        if not SaveSettings(settings_file, updated):
            return
        settings.update(updated)

        # Update the globals that ImportFile() reads, and the main window labels
        payer_name, payer_iban, payer_bic, currency = name, str(iban_obj), bic_raw, currency_raw
        payer_name_label.config(text=payer_name)
        payer_iban_label.config(text=payer_iban)
        payer_bic_label.config(text=payer_bic)
        currency_label.config(text=currency)
        dialog.destroy()

    btn_frame = tk.Frame(dialog)
    btn_frame.grid(row=len(fields) + 2, column=0, columnspan=2, pady=12)
    tk.Button(btn_frame, text="Save", width=10, command=on_ok).grid(row=0, column=0, padx=6)
    tk.Button(btn_frame, text="Cancel", width=10, command=dialog.destroy).grid(row=0, column=1, padx=6)

    CenterOverParent(dialog, parent)
    parent.wait_window(dialog)


# Settings > Structured addresses: when set, every payee needs a structured postal address, which is written into the SEPA XML file. Saved to settings.json ("require_structured_address") and applied to payment files imported afterwards.
def StructuredAddressDialog(parent):
    dialog = tk.Toplevel(parent)
    dialog.title("Structured addresses")
    dialog.transient(parent)
    dialog.resizable(False, False)
    dialog.grab_set()

    SettingsWarningLabel(dialog).grid(row=0, column=0, sticky="w", padx=16, pady=(14, 10))

    require_var = tk.BooleanVar(value=structured_address)
    tk.Checkbutton(dialog, text="Require structured addresses", variable=require_var).grid(row=1, column=0, sticky="w", padx=12)

    tk.Label(dialog, text="If set, the payment file contains the postal address of each payee (street, "
                          "building number, post code, town and country), as required by the Swiss Payment "
                          "Standards. Addresses are read from payment files of zTree 6 v80 or later. Payees "
                          "with an incomplete address or an unknown country are discarded on import.",
             fg="gray", wraplength="4.5i", justify="left").grid(row=2, column=0, sticky="w", padx=16, pady=(4, 0))

    def on_ok():
        global structured_address
        new_value = require_var.get()
        if new_value != structured_address:
            # Save a copy first and only apply it once writing succeeded
            updated = dict(settings, require_structured_address=new_value)
            if not SaveSettings(settings_file, updated):
                return
            settings.update(updated)
            structured_address = new_value
        dialog.destroy()

    btn_frame = tk.Frame(dialog)
    btn_frame.grid(row=3, column=0, pady=12)
    tk.Button(btn_frame, text="OK", width=10, command=on_ok).grid(row=0, column=0, padx=6)
    tk.Button(btn_frame, text="Cancel", width=10, command=dialog.destroy).grid(row=0, column=1, padx=6)

    CenterOverParent(dialog, parent)
    parent.wait_window(dialog)

# Set up the file viewer for after a .pay file has been opened
def FileView(data_rows, config):
    with_address = config.get("structured_address", False)
    columns = ("Index", "Name", "Address", "IBAN", "BIC", "Amount") if with_address else ("Index", "Name", "IBAN", "BIC", "Amount")

    preview_window = tk.Toplevel(root)
    preview_window.title("Payment Preview")
    preview_window.geometry("1100x400" if with_address else "800x400")

    tree_frame = tk.Frame(preview_window)
    tree_frame.pack(fill="both", expand=True, pady=10)
    
    # Scrollbars
    tree_scroll_y = tk.Scrollbar(tree_frame, orient="vertical")
    tree_scroll_x = tk.Scrollbar(tree_frame, orient="horizontal")
    
    # Treeview widget
    tree = ttk.Treeview(
        tree_frame,
        columns=columns,
        show="headings",
        yscrollcommand=tree_scroll_y.set,
        xscrollcommand=tree_scroll_x.set
    )
    
    # Configure scrollbars
    tree_scroll_y.config(command=tree.yview)
    tree_scroll_x.config(command=tree.xview)
    
    tree_scroll_y.pack(side="right", fill="y")
    tree_scroll_x.pack(side="bottom", fill="x")
    tree.pack(side="left", fill="both", expand=True)
    
    # Column headings and widths
    for col in columns:
        tree.heading(col, text = col)
        anchor = "e" if col == "Amount" else "w"
        width = 60 if col in ("Index", "Amount") else 300 if col == "Address" else 180
        tree.column(col, width=width, anchor=anchor)

    # Clear and re-insert all rows with index
    def refresh_tree():
        for item in tree.get_children():
            tree.delete(item)
        for idx, row in enumerate(data_rows, 1):
            values = {"Index": idx, "Name": row["name"], "Address": FormatAddress(row.get("address")),
                      "IBAN": row["iban"], "BIC": row.get("bic") or "", "Amount": f"{row['amount']:.2f}"}
            tree.insert("", "end", values=[values[col] for col in columns])

    refresh_tree()

    def profit_masschange():
        def apply_profit_masschange():
            try:
                delta = Decimal(entry_amount_change.get().strip().replace(",", ".")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            except InvalidOperation:
                messagebox.showerror("Invalid Input", "Please enter a valid number.")
                return

            for row in data_rows:
                row["amount"] += delta

            refresh_tree()
            add_window.destroy()

        add_window = tk.Toplevel(preview_window)
        add_window.title("Add amount to all payoffs")
        tk.Label(add_window, text = "Enter amount to add (e.g., 5 or -3):").grid(row=0, column=0, padx=10, pady=10)
        entry_amount_change = tk.Entry(add_window, width=10, justify="left")
        entry_amount_change.grid(row=0, column=1, padx=10, pady=10)
        tk.Button(add_window, text = "Apply", command=apply_profit_masschange).grid(row=1, column=0, columnspan=2, pady=10)

    def add_surplus_participant():
        def save_surplus_participant():
            name = SepaClean(surplus_name.get())
            iban_raw = surplus_iban.get().strip().replace(" ", "").upper()
            amount_str = surplus_amount.get().strip()

            if not name or not iban_raw or not amount_str:
                messagebox.showwarning("Missing Info", "Please complete all fields.")
                return

            try:
                IBAN(iban_raw)
                amount = Decimal(amount_str.replace(',', '.')).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            except Exception:
                messagebox.showwarning("Invalid Input", "Check IBAN and amount format.")
                return

            bic = IBAN(iban_raw).bic
            entry = {"name": name, "iban": iban_raw, "bic": bic, "amount": amount}

            if with_address:
                address, _, error = BuildAddress({key: widget.get() for key, widget in address_entries.items()})
                if error:
                    messagebox.showwarning("Invalid Address", f"Please check the address: {error}.", parent=add_window)
                    return
                entry["address"] = address

            data_rows.append(entry)
            data_rows.sort(key=lambda r: r["name"].lower())
            refresh_tree()
            add_window.destroy()

        add_window = tk.Toplevel(preview_window)
        add_window.title("Add Surplus Participant")
        
        tk.Label(add_window, text = "Name:").grid(row=0, column=0, sticky="e")
        tk.Label(add_window, text = "IBAN:").grid(row=1, column=0, sticky="e")
        tk.Label(add_window, text = "Amount:").grid(row=2, column=0, sticky="e")

        surplus_name = tk.Entry(add_window, width=40)
        surplus_iban = tk.Entry(add_window, width=40)
        surplus_amount = tk.Entry(add_window, width=40, justify="left")
        
        name_placeholder = tk.Label(add_window, text = "Format: Firstname Lastname", fg="gray", anchor="w", justify="left")
        amount_placeholder = tk.Label(add_window, text = "Format: 7", fg="gray", anchor="w", justify="left")

        surplus_name.grid(row=0, column=1, padx=10, pady=5)
        surplus_iban.grid(row=1, column=1, padx=10, pady=5)
        surplus_amount.grid(row=2, column=1, padx=10, pady=5)
        
        name_placeholder.grid(row=0, column=2, sticky="w", padx=(5,10))
        amount_placeholder.grid(row=2, column=2, sticky="w", padx=(5,10))

        # Address fields, only when structured addresses are required
        address_entries = {}
        if with_address:
            address_fields = [
                ("Street:", "street_name", ""),
                ("Building number:", "building_number", ""),
                ("Post code:", "postcode", ""),
                ("Town:", "town", ""),
                ("Country:", "country", "e.g. Deutschland or DE"),
            ]
            for i, (label, key, hint) in enumerate(address_fields, start=3):
                tk.Label(add_window, text = label).grid(row=i, column=0, sticky="e")
                address_entries[key] = tk.Entry(add_window, width=40)
                address_entries[key].grid(row=i, column=1, padx=10, pady=5)
                tk.Label(add_window, text = hint, fg="gray", anchor="w", justify="left").grid(row=i, column=2, sticky="w", padx=(5,10))

        tk.Button(add_window, text = "Add", command = save_surplus_participant).grid(row=3 + len(address_entries), column=0, columnspan=2, pady=10)

    def confirm_and_generate():
        try:
            
            # Build safe default filename
            experiment_raw = NoUmlauts(config["experiment"])
            reference_raw = NoUmlauts(config["reference"])
            safe_experiment = experiment_raw.replace(" ", "_").replace(".", "").replace(":", "")
            safe_reference = reference_raw.replace(" ", "_").replace(".", "").replace(":", "")
            default_basename = f"{safe_experiment}_{safe_reference}"

            # SEPA only allows positive transfer amounts (can happen after "Add amount to all payoffs" with a negative value)
            invalid_rows = [(idx, row) for idx, row in enumerate(data_rows, 1) if row["amount"] <= 0]
            if invalid_rows:
                info = "\n".join(f"Row {idx}: {row['name']} ({row['amount']:.2f})" for idx, row in invalid_rows)
                messagebox.showerror("Invalid Amounts", f"All payment amounts must be greater than zero. Please check:\n\n{info}")
                return

            sepa = SepaTransfer(config, schema = schema, clean=True)
            for idx, row in enumerate(data_rows, 1):
                try:
                    # Unique across sessions so the bank's duplicate detection isn't tripped.
                    # Stored back on the row so the anonymous PDF can identify each payment by it.
                    endtoend_id = uuid.uuid4().hex
                    row["endtoend_id"] = endtoend_id
                    payment = {
                        "name": row["name"][:70],
                        "IBAN": row["iban"],
                        "amount": int(row["amount"] * 100),
                        "execution_date": datetime.date.today() + datetime.timedelta(days=2),
                        "description": config["reference"][:140],
                        "endtoend_id": endtoend_id
                    }
                    # Omit the BIC key when unknown: sepaxml emits an empty <BIC/>
                    # for "" which fails schema validation, but skips it when absent
                    if row.get("bic"):
                        payment["BIC"] = row["bic"]
                    if with_address:
                        payment["address"] = row["address"]
                    sepa.add_payment(payment)
                except Exception as e:
                    raise Exception(f"Error in row {idx} ({row['name']} - {row['iban']}): {e}")
    
            # Offer to print the regular (non-anonymous) PDF before continuing.
            # A throwaway copy is generated in the temp directory and handed to
            # the OS "print" verb, which sends it to the default printer. The
            # real PDFs are still written to the chosen location further below.
            # The temp file is left for the OS to clean up: the print handler
            # opens it asynchronously, so deleting it here could cut printing off.
            if AskPrintOption(preview_window):
                try:
                    tmp_pdf = os.path.join(tempfile.gettempdir(), default_basename + "_print.pdf")
                    MakePDF(tmp_pdf, config.get("experiment"), data_rows, config.get("currency"), config.get("reference"), anonymous=False)
                    os.startfile(tmp_pdf, "print")
                except Exception as e:
                    messagebox.showwarning("Print Failed", f"Could not print the PDF:\n{e}", parent=preview_window)

            # Ask about zipping/encryption first. Cancelling/closing the dialog
            # aborts the export (nothing has been written yet) and returns to the
            # payment list.
            zip_choice = AskZipOptions(preview_window)
            if zip_choice is None:
                return

            # Then choose where to save. When zipping, offer the .zip extension so
            # the proposed file matches what actually ends up on disk.
            if zip_choice["zip"]:
                save_ext, save_types = ".zip", [("Zip files", "*.zip")]
            else:
                save_ext, save_types = ".xml", [("XML files", "*.xml")]
            output_path = filedialog.asksaveasfilename(
                defaultextension=save_ext,
                filetypes=save_types,
                initialfile=default_basename + save_ext
            )

            if output_path:
                # The chosen path may carry the .zip or .xml extension; derive the
                # base name and always write the XML/PDFs from that.
                base_path = os.path.splitext(output_path)[0]
                xml_path = base_path + ".xml"
                with open(xml_path, "wb") as out:
                    out.write(sepa.export())

                # Generate PDF next to XML with same base name, plus an
                # anonymous twin that lists only the End-to-End IDs (no names/IBANs).
                # Each PDF is attempted independently so a failure in one still
                # produces the other.
                generated_files = [xml_path]
                pdf_errors = []
                for path, anon in ((base_path + ".pdf", False), (base_path + "_anonymous.pdf", True)):
                    try:
                        MakePDF(path, config.get("experiment"), data_rows, config.get("currency"), config.get("reference"), anonymous=anon)
                        generated_files.append(path)
                    except Exception as e:
                        pdf_errors.append(f"{os.path.basename(path)}: {e}")

                zip_error = None
                if zip_choice["zip"]:
                    zip_path = base_path + ".zip"
                    password = zip_choice["password"] if zip_choice["encrypt"] else None
                    try:
                        MakeZip(zip_path, generated_files, password)
                        # Bundled successfully: replace the loose files with the zip.
                        for f in generated_files:
                            os.remove(f)
                    except Exception as e:
                        zip_error = str(e)

                problems = list(pdf_errors)
                if zip_error:
                    problems.append(f"Zip: {zip_error}")
                if problems:
                    messagebox.showwarning("Output Warning",
                                           "The SEPA XML file was written, but there were problems:\n" + "\n".join(problems))
                else:
                    messagebox.showinfo("Success", "Output files generated.")

                preview_window.destroy()
        except Exception as e:
            messagebox.showerror("Error", str(e))

    btn_frame = tk.Frame(preview_window)
    btn_frame.pack(pady=10)

    tk.Button(btn_frame, text = "Add amount to all payoffs", command = profit_masschange).grid(row=0, column=0, padx=10)
    tk.Button(btn_frame, text = "Add surplus participant", command = add_surplus_participant).grid(row=0, column=1, padx=10)
    tk.Button(btn_frame, text = "Generate output files", command = confirm_and_generate).grid(row=0, column=2, padx=10)
    tk.Button(btn_frame, text = "Cancel", command = preview_window.destroy).grid(row=0, column=3, padx=10)


# Make GUI resolution adaptive to screen resolution
import ctypes
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass


# Initialise GUI
root = tk.Tk()


# GUI settings 
screen_w = int(root.winfo_screenwidth())
screen_h = int(root.winfo_screenheight())
root.minsize(800, 400)
root.maxsize(screen_w, screen_h)
root.title("zTreeSepa")


# Add top menu bar
menubar = tk.Menu(root)


# Add file menu
file_menu = tk.Menu(menubar, tearoff = 0)
file_menu.add_command(label = "Import payment file", command = lambda: ImportFile(payer_name, payer_iban, payer_bic, currency, reference, reference_placeholder, experiment, experiment_placeholder))
file_menu.add_separator()
file_menu.add_command(label = "Quit", command = root.quit)
menubar.add_cascade(label = "File", menu = file_menu)


# Add settings menu (between File and Help)
settings_menu = tk.Menu(menubar, tearoff = 0)
settings_menu.add_command(label = "Payment format", command = lambda: PaymentFormatDialog(root))
settings_menu.add_command(label = "Initiating party", command = lambda: InitiatingPartyDialog(root))
settings_menu.add_command(label = "Structured addresses", command = lambda: StructuredAddressDialog(root))
menubar.add_cascade(label = "Settings", menu = settings_menu)


# Add help menu
help_menu = tk.Menu(menubar, tearoff = 0)
help_menu.add_command(label="Open GitHub", command = lambda: webbrowser.open(github_link))
help_menu.add_command(label = "About", command = lambda: tk.messagebox.showinfo("About", f"zTreeSepa\n\nVersion {version}\nVersion date: {version_date}"))
menubar.add_cascade(label = "Help", menu = help_menu)

root.config(menu=menubar)

# Use the zTreeSepa icon for the main window and every dialog. Passing
# default=... sets it as the application-wide icon so child Toplevels inherit
# it instead of falling back to the Tk feather.
try:
    if getattr(sys, 'frozen', False):
        icon_source = sys.executable  # icon is embedded in the .exe
    else:
        icon_source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
    root.iconbitmap(default=icon_source)
except Exception:
    pass

# Set up frame with initiating party infos
frame_settings = tk.LabelFrame(root, text = "Initiating party", padx=10, pady=10)
frame_settings.pack(fill="x", padx=20, pady=10)

info_label = tk.Label(root, text = "Initiating party details are read-only here.\nTo change them, use Settings > Initiating party.", fg="gray", justify="left")
info_label.pack(pady=(0, 10), padx=20, anchor="w")

payer_name = settings.get("payer_name", "")
payer_iban = settings.get("payer_iban", "")
payer_bic = settings.get("payer_bic", "")
currency = settings.get("currency", "EUR")
schema = settings.get("default_schema") or DEFAULT_SCHEMA
structured_address = bool(settings.get("require_structured_address", False))
                    
payer_name_label = tk.Label(frame_settings, text = payer_name, width=60, anchor="w")
payer_iban_label = tk.Label(frame_settings, text = payer_iban, width=60, anchor="w")
payer_bic_label = tk.Label(frame_settings, text = payer_bic, width=60, anchor="w")
currency_label = tk.Label(frame_settings, text = currency, width=60, anchor="w")

reference = tk.Entry(frame_settings, width=70, justify="left")
experiment = tk.Entry(frame_settings, width=70, justify="left")

widgets = [
    ("Payer Name:", payer_name_label),
    ("Payer IBAN:", payer_iban_label),
    ("Payer BIC:", payer_bic_label),
    ("Currency:", currency_label),
    ("Payment Reference:", reference),
    ("Experiment Name:", experiment),
]

for i, (label, widget) in enumerate(widgets):
    tk.Label(frame_settings, text = label).grid(row=i, column=0, sticky="e")
    widget.grid(row=i, column=1, padx=(10,0), pady=5, sticky="w")

# Placeholder setup
reference_placeholder = settings.get("placeholder_reference", "e.g. Payment Round 3")
experiment_placeholder = settings.get("placeholder_experiment", "e.g. Study A - Session 1")

reference_placeholder_label = tk.Label(frame_settings, text = reference_placeholder, fg="gray", anchor="w", justify="left")
reference_placeholder_label.grid(row=4, column=2, sticky="w", padx=(1,10))

experiment_placeholder_label = tk.Label(frame_settings, text = experiment_placeholder, fg="gray", anchor="w", justify="left")
experiment_placeholder_label.grid(row=5, column=2, sticky="w", padx=(1,10))

# Add button to import .pay file
tk.Button(root, text = "Import payment file", command = lambda: ImportFile(payer_name, payer_iban, payer_bic, currency, reference, reference_placeholder, experiment, experiment_placeholder), height=2, width=25).pack(pady=20)

root.mainloop()