"""Tareas de administración por consola.

Uso (en el servidor):
    python admin_cli.py create-admin

Pide email, nombre y contraseña por teclado: la contraseña nunca va en el comando ni queda en
el historial. El administrador después crea su gimnasio desde Configuración.
"""
import getpass
import sys

from member_profile import validate_new_password


def _preguntar(texto: str) -> str:
    valor = input(texto).strip()
    if not valor:
        sys.exit('Dato obligatorio: no se creó nada.')
    return valor


def create_admin() -> None:
    from app import app, bcrypt, db, User

    email = _preguntar('Email del administrador: ').lower()
    nombre = _preguntar('Nombre: ')
    apellido = input('Apellido (opcional): ').strip() or None
    clave = getpass.getpass('Contraseña (mínimo 8 caracteres): ')
    error = validate_new_password(clave)
    if error:
        sys.exit(error)
    if getpass.getpass('Repetila: ') != clave:
        sys.exit('Las contraseñas no coinciden: no se creó nada.')

    with app.app_context():
        if User.query.filter_by(email=email).first():
            sys.exit('Ya existe un usuario con ese email: no se creó nada.')
        iniciales = ''.join(p[0] for p in f'{nombre} {apellido or ""}'.split())[:2].upper() or 'A'
        usuario = User(
            email=email,
            password=bcrypt.generate_password_hash(clave).decode('utf-8'),
            name=nombre,
            last_name=apellido,
            avatar_initials=iniciales,
            role='admin',
            app_access_enabled=True,
        )
        db.session.add(usuario)
        db.session.commit()
        print(f'Administrador creado (id {usuario.id}). Entrá con ese email y configurá el gimnasio.')


COMANDOS = {'create-admin': create_admin}

if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in COMANDOS:
        sys.exit('Uso: python admin_cli.py ' + ' | '.join(COMANDOS))
    COMANDOS[sys.argv[1]]()
