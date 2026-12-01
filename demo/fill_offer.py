from pathlib import Path
import io
from butter.forms.store import FormTemplateStore
from butter.forms.filler import fill
from butter.schemas.deal import Deal, Party, PartyRole, Property, Terms
from pypdf import PdfReader
ROOT=Path(__file__).resolve().parents[1]
store=FormTemplateStore(ROOT/'backend/tests/fixtures/forms')
deal=Deal()
deal.parties.buyers=[Party(role=PartyRole.BUYER,name='Alex Example')]
deal.property=Property(address='123 Demo Lane',county='Montgomery',year_built=1972)
deal.terms=Terms(price=645000)
output=fill(store.get('test_offer'),store.blank_pdf_bytes('test_offer'),deal)
fields=PdfReader(io.BytesIO(output)).get_fields()
expected={'buyer_name':'Alex Example','property_address':'123 Demo Lane','purchase_price':'$645,000','year_built':'1972','county':'Montgomery'}
for name,value in expected.items():
    assert fields[name]['/V']==value,(name,fields[name]['/V'])
dest=ROOT/'demo/output/filled-offer.pdf'
dest.parent.mkdir(parents=True,exist_ok=True)
dest.write_bytes(output)
print(f'Filled and verified {len(expected)} PDF fields: {dest}')
