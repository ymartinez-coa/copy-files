import os
import logging
from pathlib import Path
from typing import Optional, Dict, Any, List

from google.cloud import storage
from tqdm import tqdm

logger = logging.getLogger(__name__)
#logging.basicConfig(level=logging.INFO)


def copy_folder_to_gcs(
    local_root: Optional[str] = None,
    bucket_name: str = "tests-legis",
    destination_prefix: str = "",
) -> Dict[str, Any]:
    """
    Copia archivos desde un directorio local hacia un bucket de Google Cloud Storage,
    mostrando el progreso con tqdm y respetando la estructura de subcarpetas.

    - Si local_root es None, se usa ~/Downloads (ej: C:\\Users\\<usuario>\\Downloads).
    - Si el archivo ya existe en el bucket con el mismo blob_name, NO se recopia.

    Args:
        local_root: Ruta local base desde donde copiar los archivos.
                    Si es None, se usa ~/Downloads.
        bucket_name: Nombre del bucket de destino en GCS.
        destination_prefix: Prefijo dentro del bucket (carpeta lógica),
                            por ejemplo: "input/jsons". Opcional.

    Returns:
        dict con un resumen de la operación.
    """
    logger.info("Iniciando copia de archivos locales a GCS")

    # 1. Resolver ruta local base (por defecto, ~/Downloads)
    if local_root is None:
        local_root_path = Path.home() / "Downloads/Multilegis"
    else:
        local_root_path = Path(local_root).expanduser().resolve()

    if not local_root_path.exists() or not local_root_path.is_dir():
        msg = f"La ruta local '{local_root_path}' no existe o no es un directorio."
        logger.error(msg)
        return {
            "status": "error",
            "message": msg,
            "copied_files": [],
            "skipped_files": [],
        }

    logger.info("Ruta local base: %s", local_root_path)

    # 2. Inicializar cliente de GCS y bucket
    client = storage.Client()
    bucket = client.bucket(bucket_name)

    # Normalizar el prefijo de destino (carpeta lógica en GCS)
    destination_prefix = (destination_prefix or "").strip().strip("/")
    if destination_prefix:
        destination_prefix = destination_prefix + "/"

    files_to_copy: List[Dict[str, Any]] = []
    skipped_files: List[str] = []

    # 3. Primera pasada: determinar qué archivos hay que copiar y el total de bytes1
    logger.info("Escaneando archivos locales y verificando existencia en GCS...")
    total_bytes_to_copy = 0

    for root, _, files in os.walk(local_root_path):
        root_path = Path(root)
        for fname in files:
            local_file_path = root_path / fname

            # Ruta relativa respecto de la raíz local (para mantener estructura)
            rel_path = local_file_path.relative_to(local_root_path)

            # Construimos el blob name respetando subcarpetas
            blob_name = destination_prefix + str(rel_path).replace(os.sep, "/")
            blob = bucket.blob(blob_name)

            # Si el blob ya existe, lo saltamos
            if blob.exists():
                skipped_files.append(blob_name)
                logger.debug("Saltando (ya existe en GCS): %s", blob_name)
                continue

            file_size = local_file_path.stat().st_size
            total_bytes_to_copy += file_size

            files_to_copy.append(
                {
                    "local_path": local_file_path,
                    "blob_name": blob_name,
                    "size": file_size,
                }
            )

    if not files_to_copy:
        msg = (
            "No hay archivos para copiar: todos los archivos ya existen en el bucket "
            "o no se encontraron archivos en el directorio origen."
        )
        logger.info(msg)
        return {
            "status": "ok",
            "message": msg,
            "copied_files": [],
            "skipped_files": skipped_files,
        }

    # 4. Subir archivos con barra de progreso por bytes
    class TqdmFile:
        """
        Wrapper de archivo para actualizar una barra de progreso de tqdm a medida
        que se leen bytes (utilizado por blob.upload_from_file).
        """

        def __init__(self, file_obj, progress_bar):
            self._file = file_obj
            self._progress_bar = progress_bar

        def read(self, n=-1):
            data = self._file.read(n)
            if data:
                self._progress_bar.update(len(data))
            return data

        def __getattr__(self, name):
            # Reenvía cualquier otro atributo al file interno
            return getattr(self._file, name)

    copied_files: List[str] = []

    logger.info(
        "Iniciando subida de %d archivo(s) a GCS (bucket: %s, destino: %s)",
        len(files_to_copy),
        bucket_name,
        destination_prefix or "/",
    )

    with tqdm(
        total=total_bytes_to_copy,
        unit="B",
        unit_scale=True,
        desc="Subiendo archivos a GCS",
    ) as pbar:
        for item in files_to_copy:
            local_file_path: Path = item["local_path"]
            blob_name: str = item["blob_name"]
            file_size: int = item["size"]

            blob = bucket.blob(blob_name)

            try:
                with local_file_path.open("rb") as f:
                    wrapped_file = TqdmFile(f, pbar)
                    blob.upload_from_file(wrapped_file, rewind=True)

                copied_files.append(blob_name)
                logger.debug("Subido a GCS: %s (%d bytes)", blob_name, file_size)
            except Exception as e:
                logger.exception(
                    "Error subiendo archivo '%s' a blob '%s': %s",
                    local_file_path,
                    blob_name,
                    e,
                )

    msg = (
        f"Copia finalizada. Archivos copiados: {len(copied_files)}. "
        f"Archivos saltados (ya existían): {len(skipped_files)}."
    )
    logger.info(msg)

    return {
        "status": "ok",
        "message": msg,
        "copied_files": copied_files,
        "skipped_files": skipped_files,
    }


if __name__ == "__main__":
    # Ejemplo de uso directo desde línea de comandos:
    result = copy_folder_to_gcs(
        # local_root=None usa ~/Downloads por defecto
        local_root=None,
        bucket_name="tests-legis",
        destination_prefix="input",
    )
    print(result["message"])
