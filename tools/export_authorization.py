"""Export the official untouched blank form for printing. Does not sign it."""
from pathlib import Path
import fitz
import win32com.client
ROOT = Path(__file__).resolve().parents[1]
source = ROOT/'private/ASUS_Authorization_Official_Blank.docx'
output = ROOT/'private/ASUS_Authorization_Official_Blank.pdf'
assert source.is_file(), 'Download the official blank authorization form into private/ first.'
app = win32com.client.DispatchEx('Word.Application')
app.Visible = False
app.DisplayAlerts = 0
app.AutomationSecurity = 3
try:
    doc = app.Documents.Open(str(source), ReadOnly=True, AddToRecentFiles=False)
    doc.ExportAsFixedFormat(str(output), 17)
    doc.Close(False)
finally:
    app.Quit()
with fitz.open(output) as pdf:
    assert len(pdf) >= 1
    print('Untouched official blank form: '+str(len(pdf))+' pages; no signature or identity fields supplied.')
