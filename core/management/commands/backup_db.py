import gzip
import os
import subprocess
import shutil
from datetime import datetime
from pathlib import Path
from django.core.management.base import BaseCommand
from django.conf import settings
from django.core.mail import EmailMessage
from decouple import config


class Command(BaseCommand):
    help = 'Crea copia de seguridad de la base de datos y opcionalmente la envía por email'

    def add_arguments(self, parser):
        parser.add_argument('--no-email', action='store_true', help='No enviar email')
        parser.add_argument('--email-only', action='store_true', help='Solo enviar el último backup por email')

    def handle(self, *args, **options):
        backup_dir = Path(config(
            'BACKUP_DIR',
            default='C:/copieSec' if os.name == 'nt' else str(Path.home() / 'backups')
        ))
        backup_dir.mkdir(parents=True, exist_ok=True)
        keep = config('BACKUP_KEEP', default=3, cast=int)

        fecha = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        db_path = Path(settings.BASE_DIR) / 'db.sqlite3'

        if options['email_only']:
            files = sorted(self._backup_files(backup_dir), reverse=True)
            if not files:
                self.stdout.write(self.style.ERROR('No hay backups previos'))
                return
            self._send_email(files[0])
            return

        # Crear backup comprimido (.sql.gz) o fallback a .sqlite3.gz
        gz_path = backup_dir / f'db-backup-{fecha}.sql.gz'
        try:
            result = subprocess.run(
                ['sqlite3', str(db_path), '.dump'],
                capture_output=True, text=True, check=True
            )
            with gzip.open(gz_path, 'wt', encoding='utf-8') as f:
                f.write(result.stdout)
            backup_path = gz_path
            self.stdout.write(self.style.SUCCESS(f'Backup SQL comprimido creado: {backup_path}'))
        except (subprocess.CalledProcessError, FileNotFoundError):
            gz_path = backup_dir / f'db-backup-{fecha}.sqlite3.gz'
            with open(db_path, 'rb') as f_in, gzip.open(gz_path, 'wb') as f_out:
                shutil.copyfileobj(f_in, f_out)
            backup_path = gz_path
            self.stdout.write(self.style.SUCCESS(f'Backup binario comprimido creado: {backup_path}'))

        log_path = backup_dir / 'log.txt'
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(f'Backup creado: {fecha} - {backup_path.name}\n')

        if not options['no_email']:
            self._send_email(backup_path)

        self._rotate(backup_dir, keep)

    def _backup_files(self, backup_dir):
        return [f for f in backup_dir.glob('db-backup-*') if f.is_file() and f.name != 'log.txt']

    def _rotate(self, backup_dir, keep):
        files = sorted(self._backup_files(backup_dir))
        if keep <= 0:
            to_delete = files
        else:
            to_delete = files[:-keep] if len(files) > keep else []
        for f in to_delete:
            try:
                f.unlink()
                self.stdout.write(f'Backup antiguo eliminado: {f.name}')
            except Exception as e:
                self.stdout.write(self.style.WARNING(f'No se pudo eliminar {f.name}: {e}'))

    def _send_email(self, filepath):
        emails = config('BACKUP_EMAILS', default='')
        if not emails:
            self.stdout.write(self.style.WARNING('No hay emails configurados para backup'))
            return

        to_list = [e.strip() for e in emails.split(',') if e.strip()]
        subject = f'Copia de seguridad BD - {datetime.now().strftime("%Y-%m-%d %H:%M")}'
        body = f'Adjunto copia de seguridad de la base de datos.\nFecha: {datetime.now().strftime("%Y-%m-%d %H:%M")}'
        filename = filepath.name
        if filename.endswith('.gz'):
            mimetype = 'application/gzip'
        else:
            mimetype = 'application/sql'

        msg = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, to_list)
        msg.attach(filename, filepath.read_bytes(), mimetype)
        try:
            msg.send()
            self.stdout.write(self.style.SUCCESS('Email enviado correctamente'))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error al enviar email: {e}'))
