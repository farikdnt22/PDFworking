import os
import io
import requests
import cloudconvert
from dotenv import load_dotenv
from pypdf import PdfReader, PdfWriter

load_dotenv()

CLOUDCONVERT_KEY = os.getenv('CLOUDCONVERT_API_KEY')

if CLOUDCONVERT_KEY:
    cloudconvert.configure(api_key=CLOUDCONVERT_KEY, sandbox=False)

def protect_pdf_password(original_url: str, password: str) -> bytes | None:
    try:
        response = requests.get(original_url)
        response.raise_for_status()
        input_stream = io.BytesIO(response.content)

        reader = PdfReader(input_stream)
        writer = PdfWriter()

        for page in reader.pages:
            writer.add_page(page)

        writer.encrypt(user_password=password, owner_password=password)

        output_stream = io.BytesIO()
        writer.write(output_stream)
        
        return output_stream.getvalue()

    except Exception as e:
        print(f"Local protect error: {e}")
        return None

def convert_file_to_pdf(filename: str, file_bytes: bytes) -> str | None:
    if not CLOUDCONVERT_KEY:
        print("CloudConvert Key missing")
        return None

    try:
    
        job = cloudconvert.Job.create(payload={
            "tasks": {
                "import-upload": {
                    "operation": "import/upload"
                },
                "convert-task": {
                    "operation": "convert",
                    "input": "import-upload",
                    "input_format": "docx",
                    "output_format": "pdf"
                },
                "export-url": {
                    "operation": "export/url",
                    "input": "convert-task",
                    "inline": False,
                    "archive_multiple_files": False
                }
            }
        })

        
        upload_task = next(task for task in job['tasks'] if task['name'] == 'import-upload')
        

        form = upload_task['result']['form']
        upload_url = form['url']
        upload_params = form['parameters']

        
        files = {
            'file': (filename, io.BytesIO(file_bytes))
        }
        requests.post(upload_url, data=upload_params, files=files)

        job = cloudconvert.Job.wait(id=job['id'])

        if job['status'] == 'finished':
            for task in job['tasks']:
                if task['name'] == 'export-url' and task['status'] == 'finished':
                    return task['result']['files'][0]['url']
            return None
        else:
            print(f"CloudConvert status: {job['status']}")
            return None

    except Exception as e:
        print(f"CloudConvert error: {e}")
        return None