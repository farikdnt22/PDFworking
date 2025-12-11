import io
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image as RLImage
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from PIL import Image as PILImage

try:
    pdfmetrics.registerFont(TTFont('Arial', 'arial.ttf'))
    font_name = 'Arial'
except:
    try:
        pdfmetrics.registerFont(TTFont('DejaVuSans', 'DejaVuSans.ttf'))
        font_name = 'DejaVuSans'
    except:
        font_name = 'Helvetica'

styles = getSampleStyleSheet()
custom_style = ParagraphStyle(
    'CustomStyle',
    parent=styles['Normal'],
    fontName=font_name,
    fontSize=12,
    leading=15,
    spaceAfter=10
)

def generate_custom_pdf(data_list: list) -> bytes:
    output_stream = io.BytesIO()
    
    margin = 2 * cm
    
    doc = SimpleDocTemplate(
        output_stream, 
        pagesize=A4,
        rightMargin=margin, leftMargin=margin,
        topMargin=margin, bottomMargin=margin
    )
    
    story = [] 
    
    max_width = A4[0] - (2 * margin)
    max_height = A4[1] - (2 * margin)

    for item in data_list:
        if isinstance(item, str):
            text_content = item.replace('\n', '<br/>')
            p = Paragraph(text_content, custom_style)
            story.append(p)
            
        elif isinstance(item, io.BytesIO):
            try:
                item.seek(0)
                pil_img = PILImage.open(item)
                img_width, img_height = pil_img.size
                
                width_ratio = max_width / img_width
                height_ratio = max_height / img_height
                
                scale_factor = min(width_ratio, height_ratio, 1.0)
                
                display_width = img_width * scale_factor
                display_height = img_height * scale_factor

                item.seek(0)
                rl_img = RLImage(item, width=display_width, height=display_height)
                
                story.append(rl_img)
                story.append(Spacer(1, 12))
                
            except Exception as e:
                print(f"Error processing image for PDF: {e}")
                story.append(Paragraph("[Ошибка: Не удалось добавить изображение]", custom_style))

    doc.build(story)
    return output_stream.getvalue()