import os
import pandas as pd
import json
import fitz


def process_file(file_path):
    extension = os.path.splitext(file_path)[1].lower()

    if extension == ".csv":
        return process_csv(file_path)

    elif extension in [".xlsx", ".xls"]:
        return process_excel(file_path)

    elif extension == ".json":
        return process_json(file_path)

    elif extension == ".pdf":
        return process_pdf(file_path)

    else:
        return {
            "status": "error",
            "message": "Unsupported file format"
        }


def process_csv(file_path):
    df = pd.read_csv(file_path)

    return {
        "status": "success",
        "file_type": "CSV",
        "rows": len(df),
        "columns": list(df.columns)
    }


def process_excel(file_path):
    df = pd.read_excel(file_path)

    return {
        "status": "success",
        "file_type": "Excel",
        "rows": len(df),
        "columns": list(df.columns)
    }


def process_json(file_path):
    with open(file_path, "r", encoding="utf-8") as file:
        data = json.load(file)

    return {
        "status": "success",
        "file_type": "JSON",
        "data_type": type(data).__name__
    }


def process_pdf(file_path):
    document = fitz.open(file_path)

    text = ""

    for page in document:
        text += page.get_text()

    return {
        "status": "success",
        "file_type": "PDF",
        "pages": len(document),
        "text_length": len(text)
    }