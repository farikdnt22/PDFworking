import requests
import os
import time  
from dotenv import load_dotenv

load_dotenv() 

PDFMONKEY_API_KEY = os.getenv('PDFMONKEY_API_KEY')
PDFMONKEY_TEMPLATE_ID = os.getenv('PDFMONKEY_TEMPLATE_ID')


def create_pdf_monkey_doc(payload_data: dict) -> str | None:
    
    API_URL = 'https://api.pdfmonkey.io/api/v1/documents'
    
    if not PDFMONKEY_API_KEY or not PDFMONKEY_TEMPLATE_ID:
        print("Критическая ошибка: PDFMONKEY_KEY или PDFMONKEY_TEMPLATE_ID не найдены.")
        return None

    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {PDFMONKEY_API_KEY}'
    }
    
    data_to_send = {
        "document": {
            "document_template_id": PDFMONKEY_TEMPLATE_ID,
            "payload": payload_data,
            "status": "pending" 
        }
    }

    try:
        print("Отправка запроса в PDFMonkey...")
        response = requests.post(API_URL, headers=headers, json=data_to_send)
        
        response.raise_for_status() 
        
        result = response.json()
        
        document_id = result.get('document', {}).get('id')
        if not document_id:
            print("Ошибка: API не вернул ID документа в первом ответе.")
            print("Ответ сервера:", result)
            return None

        print(f"Документ создан с ID: {document_id}. Начинаем проверку статуса...")
        
        attempts = 0
        while attempts < 10:
            print(f"Попытка {attempts+1}/10: Ждем 3 секунды...")
            time.sleep(3) 
            
            doc_url = f"{API_URL}/{document_id}"
            status_response = requests.get(doc_url, headers=headers)
            status_response.raise_for_status()
            
            doc_data = status_response.json().get('document', {})
            status = doc_data.get('status')
            
            print(f"Текущий статус: {status}")
            
            if status == 'success':
                # УСПЕХ!
                download_url = doc_data.get('download_url')
                if download_url:
                    print(f"PDFMonkey: Успех! Ссылка: {download_url}")
                    return download_url
                else:
                    print("PDFMonkey: Ошибка! Статус 'success', но download_url все равно пустой.")
                    return None
            
            if status == 'failure':
                print(f"PDFMonkey: Ошибка! Статус 'failure'.")
                print(f"Причина: {doc_data.get('failure_cause')}")
                return None
            
            
            attempts += 1
        
        print("PDFMonkey: Ошибка! Документ слишком долго генерируется (тайм-аут 30 сек).")
        return None

    except requests.exceptions.HTTPError as e:

        print(f"Ошибка API PDFMonkey: {e.response.status_code}")
        print(f"Ответ сервера: {e.response.text}")
        return None
    except requests.exceptions.RequestException as e:

        print(f"Сетевая ошибка при запросе к PDFMonkey: {e}")
        return None
    