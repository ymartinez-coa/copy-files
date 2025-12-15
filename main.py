from dotenv import load_dotenv
import os

load_dotenv()  

print("Credenciales GCP:",
    os.getenv("GOOGLE_APPLICATION_CREDENTIALS"))


from utils.gcs_uploader import copy_folder_to_gcs

resultado = copy_folder_to_gcs(
    bucket_name="tests-legis",
    destination_prefix="jsons"
)

print(resultado["status"])
print(resultado["message"])
print("Archivos copiados:", len(resultado["copied_files"]))
print("Archivos saltados:", len(resultado["skipped_files"]))