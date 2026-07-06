import logging
from io import BytesIO
from jinja2 import Template
from xhtml2pdf import pisa

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def generate_pdf(html_template: str, data: dict) -> bytes:
    """
    Render HTML with Jinja2 data and convert to PDF bytes
    """

    # Ensure data is dict
    if not isinstance(data, dict):
        data = {}

    # Render HTML
    template = Template(html_template)
    rendered_html = template.render(**data)

    # Convert to PDF
    pdf_stream = BytesIO()
    pisa_status = pisa.CreatePDF(rendered_html, dest=pdf_stream)

    if pisa_status.err:
        raise RuntimeError("PDF generation failed")

    return pdf_stream.getvalue()
