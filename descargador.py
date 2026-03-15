"""
Descargador Universal de Fotos y Videos
Soporta: Instagram, Pinterest, TikTok y enlaces directos.
"""

import instaloader
import requests
import os
import re
import sys
from urllib.parse import urlparse
from bs4 import BeautifulSoup

from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt, Confirm
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from rich.table import Table
from rich import box

console = Console()

# ─── Configuración ────────────────────────────────────────────────────────────

CARPETA_DESCARGAS = "mis_descargas"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}


# ─── Utilidades ───────────────────────────────────────────────────────────────

def _asegurar_carpeta(carpeta: str) -> str:
    """Crea la carpeta de descargas si no existe y devuelve la ruta."""
    os.makedirs(carpeta, exist_ok=True)
    return carpeta


def _validar_url(url: str) -> bool:
    """Retorna True si el string parece una URL válida."""
    try:
        resultado = urlparse(url)
        return all([resultado.scheme in ("http", "https"), resultado.netloc])
    except Exception:
        return False


def _detectar_plataforma(url: str) -> str:
    """Detecta la plataforma a partir del dominio de la URL."""
    dominio = urlparse(url).netloc.lower()
    if "instagram.com" in dominio:
        return "instagram"
    if "pinterest" in dominio or "pin.it" in dominio:
        return "pinterest"
    if "tiktok.com" in dominio:
        return "tiktok"
    return "desconocido"


def _guardar_archivo(contenido: bytes, ruta: str) -> None:
    """Guarda bytes en un archivo."""
    with open(ruta, "wb") as f:
        f.write(contenido)


# ─── Descargador de Instagram ────────────────────────────────────────────────

class InstagramDownloader:
    """Descarga posts, reels y perfiles de Instagram."""

    def __init__(self, carpeta: str, con_videos: bool = False):
        self.carpeta = carpeta
        self.loader = instaloader.Instaloader(
            dirname_pattern=carpeta,
            download_pictures=True,
            download_videos=con_videos,
            download_video_thumbnails=False,
            download_geotags=False,
            download_comments=False,
            save_metadata=False,
        )
        self._logueado = False

    def login(self, usuario: str) -> bool:
        """Intenta loguearse en Instagram (necesario para perfiles privados)."""
        try:
            self.loader.login(usuario, "")  # pide contraseña interactivamente
            self._logueado = True
            console.print("[green]✔ Login exitoso[/green]")
            return True
        except instaloader.exceptions.BadCredentialsException:
            console.print("[red]✖ Credenciales incorrectas[/red]")
            return False
        except instaloader.exceptions.TwoFactorAuthRequiredException:
            console.print("[yellow]⚠ Se requiere autenticación de 2 factores[/yellow]")
            return False
        except Exception as e:
            console.print(f"[red]✖ Error de login: {e}[/red]")
            return False

    def descargar(self, url: str) -> bool:
        """Descarga un post o reel de Instagram."""
        shortcode = self._extraer_shortcode(url)
        if not shortcode:
            console.print("[red]✖ No pude extraer el código del post de esta URL.[/red]")
            console.print("[dim]  Formatos válidos: /p/CODIGO/, /reel/CODIGO/, /tv/CODIGO/[/dim]")
            return False

        try:
            post = instaloader.Post.from_shortcode(self.loader.context, shortcode)
            self.loader.download_post(post, target=shortcode)
            console.print(f"[green]✔ Instagram descargado → {self.carpeta}/{shortcode}/[/green]")
            return True
        except instaloader.exceptions.LoginRequiredException:
            console.print("[yellow]⚠ Este contenido requiere login.[/yellow]")
            if not self._logueado:
                console.print("[dim]  Usá la opción de login en el menú principal.[/dim]")
            return False
        except instaloader.exceptions.QueryReturnedNotFoundException:
            console.print("[red]✖ Post no encontrado. ¿La URL está bien?[/red]")
            return False
        except Exception as e:
            console.print(f"[red]✖ Error: {e}[/red]")
            return False

    @staticmethod
    def _extraer_shortcode(url: str) -> str | None:
        """Extrae el shortcode de una URL de Instagram (posts, reels, tv)."""
        match = re.search(r"/(p|reel|tv)/([A-Za-z0-9_-]+)", url)
        return match.group(2) if match else None


# ─── Descargador de Pinterest ────────────────────────────────────────────────

class PinterestDownloader:
    """Descarga la imagen original de un pin de Pinterest."""

    def __init__(self, carpeta: str):
        self.carpeta = carpeta

    def descargar(self, url: str) -> bool:
        """Descarga la imagen de un pin."""
        try:
            # Resolver URLs cortas (pin.it)
            response = requests.get(url, headers=HEADERS, timeout=15)
            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")

            # Buscar la imagen de mayor resolución
            img_url = None

            # Método 1: meta tag og:image
            og_img = soup.find("meta", property="og:image")
            if og_img and og_img.get("content"):
                img_url = og_img["content"]

            # Método 2: buscar en los tags <img> con src de alta res
            if not img_url:
                for img in soup.find_all("img"):
                    src = img.get("src", "")
                    if "pinimg.com" in src and "originals" in src:
                        img_url = src
                        break

            if not img_url:
                console.print("[red]✖ No pude encontrar la imagen del pin.[/red]")
                console.print("[dim]  Pinterest puede bloquear el scraping. Probá de nuevo más tarde.[/dim]")
                return False

            # Reemplazar resolución por la original si es posible
            img_url = re.sub(r"/\d+x\d+/", "/originals/", img_url)

            # Descargar la imagen
            img_response = requests.get(img_url, headers=HEADERS, timeout=15)
            img_response.raise_for_status()

            # Generar nombre del archivo
            ext = os.path.splitext(urlparse(img_url).path)[1] or ".jpg"
            pin_id = re.search(r"/pin/(\d+)", url)
            nombre = f"pinterest_{pin_id.group(1) if pin_id else 'imagen'}{ext}"
            ruta = os.path.join(self.carpeta, nombre)

            _guardar_archivo(img_response.content, ruta)
            console.print(f"[green]✔ Pinterest descargado → {ruta}[/green]")
            return True

        except requests.exceptions.RequestException as e:
            console.print(f"[red]✖ Error de conexión: {e}[/red]")
            return False
        except Exception as e:
            console.print(f"[red]✖ Error: {e}[/red]")
            return False


# ─── Descargador de TikTok ───────────────────────────────────────────────────

class TikTokDownloader:
    """Descarga videos/fotos de TikTok usando yt-dlp."""

    def __init__(self, carpeta: str):
        self.carpeta = carpeta

    def descargar(self, url: str) -> bool:
        """Descarga un video o slideshow de TikTok."""
        try:
            import yt_dlp

            opciones = {
                "outtmpl": os.path.join(self.carpeta, "tiktok_%(id)s.%(ext)s"),
                "quiet": True,
                "no_warnings": True,
            }

            with yt_dlp.YoutubeDL(opciones) as ydl:
                ydl.download([url])

            console.print(f"[green]✔ TikTok descargado → {self.carpeta}/[/green]")
            return True

        except ImportError:
            console.print("[red]✖ yt-dlp no está instalado.[/red]")
            console.print("[dim]  Ejecutá: pip install yt-dlp[/dim]")
            return False
        except Exception as e:
            console.print(f"[red]✖ Error: {e}[/red]")
            return False


# ─── Descargador Genérico ────────────────────────────────────────────────────

class GenericDownloader:
    """Descarga cualquier imagen desde un enlace directo."""

    def __init__(self, carpeta: str):
        self.carpeta = carpeta

    def descargar(self, url: str) -> bool:
        """Descarga un archivo desde un enlace directo."""
        try:
            response = requests.get(url, headers=HEADERS, timeout=15, stream=True)
            response.raise_for_status()

            content_type = response.headers.get("content-type", "")
            if "image" not in content_type and "video" not in content_type:
                console.print("[yellow]⚠ El enlace no parece ser una imagen o video.[/yellow]")
                if not Confirm.ask("¿Descargar de todas formas?"):
                    return False

            nombre = os.path.basename(urlparse(url).path) or "descarga"
            ruta = os.path.join(self.carpeta, nombre)

            _guardar_archivo(response.content, ruta)
            console.print(f"[green]✔ Guardado → {ruta}[/green]")
            return True

        except Exception as e:
            console.print(f"[red]✖ Error: {e}[/red]")
            return False


# ─── Orquestador Principal ───────────────────────────────────────────────────

class UniversalDownloader:
    """Orquestador que delega a cada descargador según la plataforma."""

    def __init__(self, con_videos: bool = False):
        self.carpeta = _asegurar_carpeta(CARPETA_DESCARGAS)
        self.instagram = InstagramDownloader(self.carpeta, con_videos)
        self.pinterest = PinterestDownloader(self.carpeta)
        self.tiktok = TikTokDownloader(self.carpeta)
        self.generico = GenericDownloader(self.carpeta)
        self.resultados: list[dict] = []

    def descargar(self, url: str) -> bool:
        """Descarga contenido de la URL detectando la plataforma."""
        if not _validar_url(url):
            console.print(f"[red]✖ URL inválida: {url}[/red]")
            self.resultados.append({"url": url, "estado": "❌ URL inválida"})
            return False

        plataforma = _detectar_plataforma(url)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            transient=True,
        ) as progress:
            progress.add_task(f"Descargando de {plataforma}...", total=None)

            if plataforma == "instagram":
                ok = self.instagram.descargar(url)
            elif plataforma == "pinterest":
                ok = self.pinterest.descargar(url)
            elif plataforma == "tiktok":
                ok = self.tiktok.descargar(url)
            else:
                console.print(f"[yellow]⚠ Plataforma desconocida ({urlparse(url).netloc}). Intentando descarga directa...[/yellow]")
                ok = self.generico.descargar(url)

        estado = "✅ OK" if ok else "❌ Error"
        self.resultados.append({"url": url, "estado": estado})
        return ok

    def descargar_batch(self, ruta_archivo: str) -> None:
        """Descarga múltiples URLs desde un archivo .txt (una por línea)."""
        if not os.path.isfile(ruta_archivo):
            console.print(f"[red]✖ Archivo no encontrado: {ruta_archivo}[/red]")
            return

        with open(ruta_archivo, "r", encoding="utf-8") as f:
            urls = [linea.strip() for linea in f if linea.strip() and not linea.startswith("#")]

        if not urls:
            console.print("[yellow]⚠ El archivo está vacío o no tiene URLs válidas.[/yellow]")
            return

        console.print(f"[cyan]📋 {len(urls)} URLs encontradas en el archivo.[/cyan]\n")

        for i, url in enumerate(urls, 1):
            console.print(f"[dim]({i}/{len(urls)})[/dim] {url}")
            self.descargar(url)
            console.print()

    def mostrar_resumen(self) -> None:
        """Muestra una tabla con el resumen de descargas."""
        if not self.resultados:
            return

        table = Table(
            title="📊 Resumen de Descargas",
            box=box.ROUNDED,
            show_lines=True,
        )
        table.add_column("#", style="dim", width=4)
        table.add_column("URL", style="cyan", max_width=60)
        table.add_column("Estado", justify="center")

        for i, r in enumerate(self.resultados, 1):
            url_corta = r["url"][:57] + "..." if len(r["url"]) > 60 else r["url"]
            table.add_row(str(i), url_corta, r["estado"])

        console.print()
        console.print(table)


# ─── Menú Interactivo ────────────────────────────────────────────────────────

def mostrar_banner():
    """Muestra el banner del programa."""
    banner = (
        "[bold cyan]📸 Descargador Universal[/bold cyan]\n"
        "[dim]Instagram · Pinterest · TikTok · Links directos[/dim]"
    )
    console.print(Panel(banner, border_style="cyan", padding=(1, 2)))


def mostrar_menu() -> str:
    """Muestra el menú principal y retorna la opción elegida."""
    console.print()
    console.print("[bold]¿Qué querés hacer?[/bold]\n")
    console.print("  [cyan]1[/cyan] · Descargar desde una URL")
    console.print("  [cyan]2[/cyan] · Descargar varias URLs (archivo .txt)")
    console.print("  [cyan]3[/cyan] · Login en Instagram")
    console.print("  [cyan]4[/cyan] · Salir")
    console.print()
    return Prompt.ask("Elegí una opción", choices=["1", "2", "3", "4"], default="1")


def main():
    mostrar_banner()

    con_videos = Confirm.ask("\n[yellow]¿Descargar videos además de fotos?[/yellow]", default=False)
    tool = UniversalDownloader(con_videos=con_videos)

    while True:
        opcion = mostrar_menu()

        if opcion == "1":
            url = Prompt.ask("\n[cyan]🔗 Pegá la URL[/cyan]")
            tool.descargar(url)

        elif opcion == "2":
            ruta = Prompt.ask("\n[cyan]📄 Ruta del archivo .txt[/cyan]", default="urls.txt")
            tool.descargar_batch(ruta)

        elif opcion == "3":
            usuario = Prompt.ask("\n[cyan]👤 Tu usuario de Instagram[/cyan]")
            tool.instagram.login(usuario)

        elif opcion == "4":
            tool.mostrar_resumen()
            console.print("\n[bold cyan]¡Hasta la próxima! 👋[/bold cyan]\n")
            break


if __name__ == "__main__":
    main()
