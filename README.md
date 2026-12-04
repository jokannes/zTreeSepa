# zTreeSepa

This is a tool to create a SEPA XML batch payment file from zTree payment files for convenient bank transfers to lab subjects.

# Description

The zTree software for economic experiments (Fischbacher, 2007) automatically creates a payment file at the end of a lab session. The zTreeSepa tool allows manual addition of surplus participants and automatic conversion of the payment info to a SEPA XML payment file according to the pain.001.001.09 schema (other schemas are available).

# Usage

## Downloading the tool

You can either build the tool yourself using Python or you can download the .exe in the Releases area. For that, click on the tag at the top of the repository and download the .exe file.

## How to get a payment file from zTree

For detailed information, please refer to the zTree manual. In short, after your treatment(s), you should run a questionnaire with an address form in it, where you collect the full name of your participants, as well as their IBAN. From zTree 6 v80 onwards, the address form has a dedicated IBAN field and can also collect the participants' postal addresses (street, house number, zip code, town and country). In older versions, collect the IBAN in the address field. zTreeSepa detects automatically which of these layouts a payment file uses. After the conclusion of the questionnaire, the payment files are automatically created.

## Setting the initiating party

You can set your institution's banking details (name, IBAN, BIC and currency) under Settings > Initiating party. When you first run zTreeSepa, the details are filled with testing data. The account you set here will be the debitor account of the payment. If you leave the BIC empty, it is looked up automatically from the IBAN. Specify the currency with the three-letter code according to the ISO 4217 standard. In zTreeSepa, you set the payment reference, which will be the same for each individual transaction. Specify the experiment name for documentation reasons. Your institution details are saved permanently in the settings.json in the same directory as the .exe (or .py script, depending on how you run it), so that you don't have to re-enter them each time you use the tool. You can still edit settings.json manually if you prefer.

## Structured addresses

Some banks require the postal address of each payee, e.g. Swiss banks under the Swiss Payment Standards (SIX) from 14 November 2026. If you turn on Settings > Structured addresses, zTreeSepa writes each payee's address into the SEPA XML file as a structured address (street, building number, post code, town and country, the latter as a two-letter ISO country code). This only works with payment files from zTree 6 v80 or later in which the address form collected the addresses. All five fields are mandatory: payees with an empty field, or with a country that can't be recognised, are discarded on import and listed in a warning (you can add them again as surplus participants, where you then also enter the address). Apart from the country, the fields are not checked for correctness, so check the addresses in the preview. With the setting turned off (default), addresses are ignored and the payment file is the same as in previous versions.

## Importing the payment file and adding surplus participants

Import the combo payment file into the tool (format: DATE\_TIME\_combo.pay - note: older zTree versions only output the .pay file - you can use that instead). You will see a preview of the data in the file, with the option to add surplus participants. You can also add a fixed amount to all payments (e.g., if you want to compensate subjects for some unforeseen event during the session). If you are happy with the preview, you can generate the SEPA payment file. This will output an XML file in the specified directory, along with two PDFs containing info on all the transactions that you can sign or file away for documentation reasons: a regular one and an anonymous one that lists only the unique end-to-end ID of each payment instead of names and IBANs. After generation you can optionally bundle all output files into a single zip, which can be password-protected (AES-256). Note that AES-encrypted zips require an AES-capable extractor such as 7-Zip, WinRAR or PeaZip; the Windows Explorer built-in extractor cannot open them.

## Getting the file to the bank

Once the SEPA file has been generated, you can directly transfer it to your bank. Depending on the setup, you can use an automatic electronic payment tool for this or you can upload the file to your online banking platform (you may have to contact your bank and ask for the option to submit XML files).

# Capabilities \& Limitations

The tool supports payment files from zTree versions 4, 5 and 6 (including the address form of zTree 6 v80 and later with its dedicated IBAN field). Other versions may work too, but I haven't tested them. The tool contains an automatic BIC (bank identifier code) lookup, so that your lab subjects don't need to input the BIC separately. It also contains an IBAN validation to ensure there are no erroneous IBAN entries.



The default XML schema is pain.001.001.09, but you can choose a different schema under Settings > Payment format. pain.001.001.03 (legacy), pain.001.001.10 and pain.001.001.11 are available. Changing the payment format or the initiating party can lead to invalid payment files, and to the bank rejecting these payments, so only do this if you know what you're doing (e.g. if your bank explicitly asks for a different schema).


Note that you can only add new transactions, but you cannot amend existing rows in the preview. I may add this feature later depending on demand. So far, I have only tested it for payments within Germany. In theory, it should also work for other SEPA countries as the payment file format is highly standardised. If you have any feature requests, feel free to contact me at jokannes@proton.me :)

# Liability

I guess it probably goes without saying, but I don't accept any liability for any issues or erroneous transfers that happen using this tool. Please do make sure that you check your output file thoroughly before transferring it to the bank.

# References

Fischbacher, Urs. (2007). Z-Tree: Zurich Toolbox for Ready-Made Economic Experiments. Exp. Econ. 10, 171-178. Experimental Economics. 10. 171-178. 10.1007/s10683-006-9159-4.

