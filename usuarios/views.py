import base64
import hashlib
import secrets
import os

from datetime import datetime, timezone as datetime_timezone
from io import BytesIO

import pyotp
import qrcode

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth import login as django_login
from django.core import signing
from django.core.exceptions import ImproperlyConfigured
from django.core.signing import BadSignature, SignatureExpired
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.utils import timezone

from rest_framework import generics, serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import (
    IsAuthenticated,
    AllowAny,
    IsAdminUser,
    DjangoModelPermissions,
)
from rest_framework.response import Response

from rest_framework_simplejwt.tokens import RefreshToken

from drf_spectacular.utils import (
    extend_schema,
    OpenApiResponse,
    OpenApiParameter,
    inline_serializer,
)

from servicios.models import ServicioProfesional

from .models import (
    Perfil,
    DocumentoVerificacion,
    DesafioLogin,
    CodigoRecuperacionMFA,
    IntentoAutenticacion,
)

from .serializers import (
    RegistroUsuarioSerializer,
    DocumentoVerificacionSerializer,
    AdminDocumentoVerificacionSerializer,
    MiPerfilSerializer,
    ProfesionalDisponibleSerializer,
)
from django.urls import reverse

User = get_user_model()

# =========================================================
# FUNCIONES AUXILIARES
# =========================================================
def generar_token_email(usuario_id, email):
    return signing.dumps(
        {
            'usuario_id': usuario_id,
            'email': email,
            'proposito': 'verificacion_email'
        },
        salt='servihome.verificacion.email'
    )


def enviar_verificacion_email(request, usuario, email):
    from servicios.notificaciones import enviar_correo

    token = generar_token_email(usuario.id, email)
    enlace = (
        request.build_absolute_uri(reverse('verificar-email'))
        + f'?token={token}'
    )

    mensaje = (
        f'Hola {usuario.username},\n\n'
        'Para verificar tu correo electrónico en ServiHome, '
        'abre el siguiente enlace:\n\n'
        f'{enlace}\n\n'
        'Este enlace vence en 24 horas. '
        'Si no solicitaste este registro, ignora este mensaje.'
    )

    return enviar_correo(
        email,
        'Verifica tu correo electrónico - ServiHome',
        mensaje
    )
def generar_token_email(usuario_id, email):
    return signing.dumps(
        {
            'usuario_id': usuario_id,
            'email': email,
            'proposito': 'verificacion_email'
        },
        salt='servihome.verificacion.email'
    )


def enviar_verificacion_email(request, usuario, email):
    from servicios.notificaciones import enviar_correo

    token = generar_token_email(usuario.id, email)

    enlace = request.build_absolute_uri(
        reverse('verificar-email')
    ) + f'?token={token}'

    mensaje = (
        'Hola,\n\n'
        'Para verificar tu correo electrónico en ServiHome, '
        'abre el siguiente enlace:\n\n'
        f'{enlace}\n\n'
        'Este enlace vence en 24 horas.\n'
        'Si no solicitaste esta verificación, ignora este mensaje.'
    )

    return enviar_correo(
        email,
        'Verifica tu correo electrónico - ServiHome',
        mensaje
    )
# =========================================================
# CONTROL GLOBAL DE INTENTOS DE AUTENTICACIÓN
# =========================================================

LIMITE_INTENTOS_CUENTA = 5
LIMITE_INTENTOS_IP = 20
DURACION_VENTANA_INTENTOS = 15
DURACION_BLOQUEO_AUTENTICACION = 15


def obtener_clave_intento(tipo, valor):
    """Genera una clave irreversible para identificar cuenta o IP."""

    valor_normalizado = str(valor).strip().lower()

    contenido = f'servihome:{tipo}:{valor_normalizado}'

    return hashlib.sha256(
        contenido.encode('utf-8')
    ).hexdigest()


def obtener_ip_cliente(request):
    """
    Obtiene la IP de la conexión directa.

    No confía en X-Forwarded-For porque solo debe utilizarse
    cuando existe una configuración explícita de proxy confiable.
    """

    return request.META.get('REMOTE_ADDR') or 'desconocida'


def autenticacion_bloqueada(tipo, valor):
    """Comprueba si existe un bloqueo vigente."""

    clave = obtener_clave_intento(tipo, valor)

    registro = IntentoAutenticacion.objects.filter(
        tipo=tipo,
        clave=clave
    ).first()

    if not registro:
        return False

    ahora = timezone.now()

    return bool(
        registro.bloqueado_hasta
        and registro.bloqueado_hasta > ahora
    )


def registrar_fallo_autenticacion(tipo, valor):
    """Registra un fallo con protección ante solicitudes simultáneas."""

    clave = obtener_clave_intento(tipo, valor)

    limite = (
        LIMITE_INTENTOS_CUENTA
        if tipo == 'cuenta'
        else LIMITE_INTENTOS_IP
    )

    ahora = timezone.now()

    with transaction.atomic():

        registro = IntentoAutenticacion.objects.filter(
            tipo=tipo,
            clave=clave
        ).first()

        if registro is None:
            try:
                with transaction.atomic():
                    IntentoAutenticacion.objects.create(
                        tipo=tipo,
                        clave=clave,
                        intentos=0,
                        ventana_inicio=ahora
                    )
            except IntegrityError:
                # Otra solicitud creó el registro simultáneamente.
                pass

        registro = IntentoAutenticacion.objects.select_for_update().get(
            tipo=tipo,
            clave=clave
        )

        # Primero respetar cualquier bloqueo todavía vigente.
        if registro.bloqueado_hasta and registro.bloqueado_hasta > ahora:
            return True

        # Reiniciar la ventana únicamente cuando haya expirado.
        if (
            registro.ventana_inicio
            + timezone.timedelta(minutes=DURACION_VENTANA_INTENTOS)
            <= ahora
        ):
            registro.intentos = 0
            registro.ventana_inicio = ahora
            registro.bloqueado_hasta = None

        registro.intentos += 1

        if registro.intentos >= limite:
            registro.bloqueado_hasta = ahora + timezone.timedelta(
                minutes=DURACION_BLOQUEO_AUTENTICACION
            )

        registro.save()

        return bool(
            registro.bloqueado_hasta
            and registro.bloqueado_hasta > ahora
        )


def reiniciar_intentos_cuenta(username):
    """Reinicia los fallos de cuenta tras completar MFA."""

    clave = obtener_clave_intento('cuenta', username)

    IntentoAutenticacion.objects.filter(
        tipo='cuenta',
        clave=clave
    ).delete()



def exigir_profesional_aprobado(perfil):
    if (
        perfil.rol == 'profesional'
        and perfil.estado_verificacion != 'aprobado'
    ):
        raise PermissionDenied(
            'Debes estar aprobado por ServiHome para utilizar '
            'las funcionalidades profesionales.'
        )
def registrar_desafio(usuario, challenge):
    """Guarda el hash del desafío para validar su registro y uso."""

    token_hash = hashlib.sha256(
        challenge.encode('utf-8')
    ).hexdigest()

    return DesafioLogin.objects.create(
        usuario=usuario,
        token_hash=token_hash
    )


def generar_codigos_recuperacion(usuario):
    """Genera ocho códigos y almacena solamente sus hashes."""

    codigos = [
        secrets.token_hex(16).upper()
        for _ in range(8)
    ]

    with transaction.atomic():
        CodigoRecuperacionMFA.objects.filter(
            usuario=usuario
        ).delete()

        registros = []

        for codigo in codigos:
            codigo_hash = hashlib.sha256(
                codigo.encode('utf-8')
            ).hexdigest()

            registros.append(
                CodigoRecuperacionMFA(
                    usuario=usuario,
                    codigo_hash=codigo_hash
                )
            )

        CodigoRecuperacionMFA.objects.bulk_create(registros)

    return codigos


def validar_codigo_totp_unico(perfil, codigo):
    """Valida un TOTP e impide reutilizar el mismo intervalo."""

    if not codigo or not codigo.isdigit() or len(codigo) != 6:
        return False

    try:
        with transaction.atomic():
            perfil_bloqueado = type(perfil).objects.select_for_update().get(
                pk=perfil.pk
            )

            secret = perfil_bloqueado.get_totp_secret()

            if not secret:
                return False

            totp = pyotp.TOTP(secret)

            instante = timezone.now()
            timestamp = instante.timestamp()

            if not totp.verify(
                codigo,
                for_time=timestamp,
                valid_window=1
            ):
                return False

            instante_codigo = totp.timecode(
                datetime.fromtimestamp(
                    timestamp,
                    tz=datetime_timezone.utc
                )
            )

            instante_codigo = datetime.fromtimestamp(
                instante_codigo * totp.interval,
                tz=datetime_timezone.utc
            )

            if perfil_bloqueado.last_otp_at is not None:
                ultimo = perfil_bloqueado.last_otp_at

                if timezone.is_naive(ultimo):
                    ultimo = timezone.make_aware(
                        ultimo,
                        datetime_timezone.utc
                    )

                if instante_codigo <= ultimo:
                    return False

            perfil_bloqueado.last_otp_at = instante_codigo
            perfil_bloqueado.save(update_fields=['last_otp_at'])

            return True

    except (AttributeError, ImproperlyConfigured, ValueError):
        return False


def acceso_admin(request):
    """Primer paso: validar contraseña de un administrador."""

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')

        usuario = authenticate(
            request,
            username=username,
            password=password
        )

        if (
            not usuario
            or not usuario.is_active
            or not (usuario.is_staff or usuario.is_superuser)
        ):
            return render(request, 'admin/acceso.html', {
                'paso': 'credenciales',
                'error': 'Credenciales administrativas incorrectas.'
            })

        try:
            perfil = usuario.perfil
        except AttributeError:
            return render(request, 'admin/acceso.html', {
                'paso': 'credenciales',
                'error': 'El administrador no tiene un perfil configurado.'
            })

        if not perfil.two_factor_enabled:
            return render(request, 'admin/acceso.html', {
                'paso': 'credenciales',
                'error': 'Debes configurar MFA antes de acceder al panel.'
            })

        request.session['admin_mfa_pending_user_id'] = usuario.pk
        request.session['admin_mfa_attempts'] = 0

        return redirect('/admin/acceso/mfa/')

    return render(request, 'admin/acceso.html', {
        'paso': 'credenciales'
    })


def verificar_mfa_admin(request):
    """Segundo paso: validar TOTP y crear la sesión administrativa."""

    user_id = request.session.get('admin_mfa_pending_user_id')

    if not user_id:
        return redirect('/admin/acceso/')

    Usuario = get_user_model()

    usuario = Usuario.objects.filter(
        pk=user_id,
        is_active=True
    ).filter(
        Q(is_staff=True) | Q(is_superuser=True)
    ).first()

    if not usuario:
        request.session.pop('admin_mfa_pending_user_id', None)
        request.session.pop('admin_mfa_attempts', None)
        return redirect('/admin/acceso/')

    if request.method == 'POST':
        codigo = request.POST.get('codigo', '').strip()
        intentos = request.session.get('admin_mfa_attempts', 0)

        if intentos >= 5:
            request.session.pop('admin_mfa_pending_user_id', None)
            request.session.pop('admin_mfa_attempts', None)
            return redirect('/admin/acceso/')

        if validar_codigo_totp_unico(usuario.perfil, codigo):
            django_login(request, usuario)

            request.session['admin_mfa_verified_user_id'] = usuario.pk

            request.session.pop('admin_mfa_pending_user_id', None)
            request.session.pop('admin_mfa_attempts', None)

            return redirect('/admin/')

        request.session['admin_mfa_attempts'] = intentos + 1

        return render(request, 'admin/acceso.html', {
            'paso': 'mfa',
            'error': 'Código incorrecto o expirado.',
            'intentos_restantes': 4 - intentos
        })

    return render(request, 'admin/acceso.html', {
        'paso': 'mfa'
    })

def obtener_hash_challenge(challenge):
    return hashlib.sha256(
        challenge.encode('utf-8')
    ).hexdigest()


def generar_codigo_qr(usuario, perfil):
    """Genera el código QR para configurar Microsoft Authenticator."""

    if not perfil.totp_secret:
        secret = pyotp.random_base32()
        perfil.set_totp_secret(secret)
        perfil.save(update_fields=['totp_secret'])
    else:
        secret = perfil.get_totp_secret()

    uri = pyotp.TOTP(secret).provisioning_uri(
        name=usuario.email or usuario.username,
        issuer_name='ServiHome'
    )

    qr = qrcode.make(uri)
    buffer = BytesIO()
    qr.save(buffer, format='PNG')

    imagen_base64 = base64.b64encode(
        buffer.getvalue()
    ).decode('utf-8')

    return f'data:image/png;base64,{imagen_base64}'


# =========================================================
# CONFIGURACIÓN MFA
# =========================================================

@extend_schema(
    tags=['MFA'],
    summary='Configurar autenticación MFA',
    description='Genera un código QR para configurar Microsoft Authenticator.',
    request=None,
    responses={
        200: OpenApiResponse(
            response=inline_serializer(
                name='ConfigurarMFARespuesta',
                fields={
                    'mensaje': serializers.CharField(),
                    'codigo_qr': serializers.CharField(),
                },
            ),
            description='Código QR generado correctamente.',
        ),
        400: OpenApiResponse(description='MFA ya está activado.'),
        401: OpenApiResponse(description='Usuario no autenticado.'),
    },
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def configurar_mfa(request):
    """Genera la información para configurar MFA."""

    perfil = request.user.perfil

    if perfil.two_factor_enabled:
        return Response(
            {'error': 'MFA ya está activado.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    imagen_base64 = generar_codigo_qr(
        request.user,
        perfil
    )

    return Response({
        'mensaje': 'Escanea el código QR con tu aplicación autenticadora.',
        'codigo_qr': imagen_base64
    })


@extend_schema(
    tags=['MFA'],
    summary='Verificar y activar MFA',
    description='Verifica el código TOTP y activa la autenticación multifactor.',
    request={
        'application/json': {
            'type': 'object',
            'properties': {
                'codigo': {
                    'type': 'string',
                    'description': 'Código de seis dígitos de la aplicación autenticadora.',
                    'minLength': 6,
                    'maxLength': 6,
                },
            },
            'required': ['codigo'],
        },
    },
    responses={
        200: OpenApiResponse(
            response=inline_serializer(
                name='VerificarMFARespuesta',
                fields={
                    'mensaje': serializers.CharField(),
                    'codigos_recuperacion': serializers.ListField(
                        child=serializers.CharField(),
                    ),
                },
            ),
            description='MFA activado y códigos de recuperación generados.',
        ),
        400: OpenApiResponse(
            description='Código incorrecto, MFA ya activado o configuración pendiente.',
        ),
        401: OpenApiResponse(description='Usuario no autenticado.'),
    },
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def verificar_mfa(request):
    """Verifica el código y activa MFA."""

    codigo = str(request.data.get('codigo', '')).strip()
    perfil = request.user.perfil

    if perfil.two_factor_enabled:
        return Response(
            {'error': 'MFA ya está activado.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    if not perfil.totp_secret:
        return Response(
            {'error': 'Primero debes configurar MFA.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    if not validar_codigo_totp_unico(perfil, codigo):
        return Response(
            {'error': 'Código de autenticación incorrecto.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    with transaction.atomic():
        perfil = type(perfil).objects.select_for_update().get(
            pk=perfil.pk
        )

        if perfil.two_factor_enabled:
            return Response(
                {'error': 'MFA ya está activado.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        perfil.two_factor_enabled = True
        perfil.save(update_fields=['two_factor_enabled'])

        codigos = generar_codigos_recuperacion(request.user)

    return Response({
        'mensaje': 'MFA activado correctamente.',
        'codigos_recuperacion': codigos
    })


# =========================================================
# INICIO DE SESIÓN
# =========================================================

@extend_schema(
    tags=['Autenticación'],
    summary='Iniciar sesión',
    description=(
        'Valida las credenciales y genera un desafío para completar '
        'la autenticación MFA.'
    ),
    request={
        'application/json': {
            'type': 'object',
            'properties': {
                'username': {'type': 'string'},
                'password': {'type': 'string', 'format': 'password'}
            },
            'required': ['username', 'password']
        }
    },
    responses={
        200: OpenApiResponse(description='Desafío MFA generado.'),
        400: OpenApiResponse(description='Faltan credenciales.'),
        401: OpenApiResponse(description='Credenciales incorrectas.'),
        403: OpenApiResponse(description='Cuenta desactivada.')
    }
)
@api_view(['POST'])
@permission_classes([AllowAny])
def iniciar_sesion(request):
    """Valida usuario y contraseña sin entregar JWT todavía."""

    username = str(
        request.data.get('username', '')
    ).strip()

    password = request.data.get('password', '')

    if not username or not password:
        return Response(
            {'error': 'Debes ingresar usuario y contraseña.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    ip_cliente = obtener_ip_cliente(request)

    # Comprobar bloqueos globales antes de autenticar.
    cuenta_bloqueada = autenticacion_bloqueada(
        'cuenta',
        username
    )

    ip_bloqueada = autenticacion_bloqueada(
        'ip',
        ip_cliente
    )

    if cuenta_bloqueada or ip_bloqueada:
        return Response(
            {
                'error': (
                    'Demasiados intentos de autenticación. '
                    'Inténtalo nuevamente en 15 minutos.'
                )
            },
            status=status.HTTP_429_TOO_MANY_REQUESTS
        )

    usuario = authenticate(
        request,
        username=username,
        password=password
    )

    if usuario is None:
        registrar_fallo_autenticacion(
            'cuenta',
            username
        )

        registrar_fallo_autenticacion(
            'ip',
            ip_cliente
        )

        return Response(
            {'error': 'Usuario o contraseña incorrectos.'},
            status=status.HTTP_401_UNAUTHORIZED
        )

    if not usuario.is_active:
        return Response(
            {'error': 'Esta cuenta está desactivada.'},
            status=status.HTTP_403_FORBIDDEN
        )

    perfil = usuario.perfil

    # Exigir verificación del correo antes de iniciar MFA.
    if not perfil.email_verificado:
        return Response(
            {
                'error': (
                    'Debes verificar tu correo electrónico '
                    'antes de iniciar sesión.'
                )
            },
            status=status.HTTP_403_FORBIDDEN
        )

    if usuario.is_superuser or usuario.is_staff:
        rol = 'administrador'
    else:
        rol = perfil.rol

    challenge = signing.dumps(
        {
            'user_id': usuario.pk,
            'nonce': secrets.token_urlsafe(16)
        },
        salt='servihome.mfa.login'
    )

    registrar_desafio(usuario, challenge)

    if perfil.two_factor_enabled:
        return Response({
            'mensaje': 'Ingresa el código de Microsoft Authenticator.',
            'mfa_required': True,
            'challenge': challenge,
            'rol': rol
        })

    imagen_base64 = generar_codigo_qr(
        usuario,
        perfil
    )

    return Response({
        'mensaje': 'Configura Microsoft Authenticator para continuar.',
        'mfa_setup_required': True,
        'challenge': challenge,
        'codigo_qr': imagen_base64,
        'rol': rol
})


# =========================================================
# VERIFICACIÓN MFA DURANTE EL LOGIN
# =========================================================

@extend_schema(
    tags=['Autenticación'],
    summary='Verificar código MFA durante el login',
    description=(
        'Valida el desafío y un código TOTP o de recuperación. '
        'Si son correctos, entrega los tokens JWT.'
    ),
    request={
        'application/json': {
            'type': 'object',
            'properties': {
                'challenge': {'type': 'string'},
                'codigo': {'type': 'string'}
            },
            'required': ['challenge', 'codigo']
        }
    },
    responses={
        200: OpenApiResponse(description='Autenticación exitosa y tokens JWT.'),
        400: OpenApiResponse(description='Código incorrecto o formato inválido.'),
        401: OpenApiResponse(description='Desafío inválido, vencido o bloqueado.'),
        403: OpenApiResponse(description='Cuenta desactivada.')
    }
)
@api_view(['POST'])
@permission_classes([AllowAny])
def verificar_codigo_login(request):
    """Valida el desafío y el código MFA antes de entregar JWT."""

    challenge = request.data.get('challenge')
    codigo = str(request.data.get('codigo', '')).strip()

    # 1. Comprobar los campos obligatorios.
    if not challenge or not codigo:
        return Response(
            {'error': 'Debes proporcionar el desafío y el código.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    # 2. Validar el formato antes de consumir intentos.
    es_totp = len(codigo) == 6 and codigo.isdigit()

    es_recuperacion = (
        len(codigo) == 32
        and all(
            caracter in '0123456789ABCDEFabcdef'
            for caracter in codigo
        )
    )



    # 3. Validar el desafío firmado.
    try:
        datos = signing.loads(
            challenge,
            salt='servihome.mfa.login',
            max_age=600
        )
    except SignatureExpired:
        return Response(
            {'error': 'El desafío ha caducado.'},
            status=status.HTTP_401_UNAUTHORIZED
        )
    except BadSignature:
        return Response(
            {'error': 'El desafío no es válido.'},
            status=status.HTTP_401_UNAUTHORIZED
        )

    usuario_id = datos.get('user_id')

    if not usuario_id or not datos.get('nonce'):
        return Response(
            {'error': 'El desafío no es válido.'},
            status=status.HTTP_401_UNAUTHORIZED
        )

    token_hash = obtener_hash_challenge(challenge)

    # 4. Bloquear el desafío durante su validación.
    with transaction.atomic():

        try:
            desafio = DesafioLogin.objects.select_for_update().get(
                usuario_id=usuario_id,
                token_hash=token_hash
            )
        except DesafioLogin.DoesNotExist:
            return Response(
                {'error': 'El desafío no está registrado.'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        if desafio.consumido:
            return Response(
                {'error': 'El desafío ya fue utilizado.'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        if desafio.bloqueado:
            return Response(
                {'error': 'El desafío está bloqueado.'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        # 5. Obtener el usuario y su perfil.
        try:
            usuario = User.objects.get(pk=usuario_id)
            perfil = usuario.perfil
        except (User.DoesNotExist, AttributeError):
            return Response(
                {'error': 'Usuario no encontrado.'},
                status=status.HTTP_401_UNAUTHORIZED
            )

        if not usuario.is_active:
            return Response(
                {'error': 'Esta cuenta está desactivada.'},
                status=status.HTTP_403_FORBIDDEN
            )
        ip_cliente = obtener_ip_cliente(request)

        if (
            autenticacion_bloqueada('cuenta', usuario.username)
            or autenticacion_bloqueada('ip', ip_cliente)
        ):
            return Response(
                {
                    'error': (
                        'Demasiados intentos de autenticación. '
                        'Inténtalo nuevamente en 15 minutos.'
                    )
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )
        # 6. Validar TOTP o código de recuperación.
        codigo_valido = False

        if es_recuperacion and perfil.two_factor_enabled:

            codigo_hash = hashlib.sha256(
                codigo.upper().encode('utf-8')
            ).hexdigest()

            registro = CodigoRecuperacionMFA.objects.select_for_update().filter(
                usuario=usuario,
                codigo_hash=codigo_hash,
                utilizado=False
            ).first()

            if registro:
                registro.utilizado = True
                registro.fecha_uso = timezone.now()
                registro.save(
                    update_fields=['utilizado', 'fecha_uso']
                )

                codigo_valido = True

        elif es_totp:

            codigo_valido = validar_codigo_totp_unico(
                perfil,
                codigo
            )

        # 7. Controlar los intentos fallidos.
        if not codigo_valido:
            registrar_fallo_autenticacion(
                'cuenta',
                usuario.username
            )

            registrar_fallo_autenticacion(
                'ip',
                ip_cliente
            )
            desafio.intentos_fallidos += 1

            if desafio.intentos_fallidos >= 5:
                desafio.bloqueado = True

            desafio.save(
                update_fields=[
                    'intentos_fallidos',
                    'bloqueado'
                ]
            )

            if desafio.bloqueado:
                return Response(
                    {'error': 'Demasiados intentos. Desafío bloqueado.'},
                    status=status.HTTP_401_UNAUTHORIZED
                )

            return Response({
                'error': 'Código de autenticación incorrecto.',
                'intentos_restantes': 5 - desafio.intentos_fallidos
            }, status=status.HTTP_400_BAD_REQUEST)

        # 8. Consumir el desafío.
        desafio.consumido = True
        desafio.save(update_fields=['consumido'])

        # 9. Activar MFA si es la primera autenticación.
        primera_activacion = not perfil.two_factor_enabled

        if primera_activacion:
            perfil.two_factor_enabled = True
            perfil.save(update_fields=['two_factor_enabled'])

            codigos_recuperacion = generar_codigos_recuperacion(
                usuario
            )
        else:
            codigos_recuperacion = None
        reiniciar_intentos_cuenta(usuario.username)

        # 10. Generar JWT.
        refresh = RefreshToken.for_user(usuario)

        # Obtener el rol del usuario.
        if usuario.is_superuser or usuario.is_staff:
            rol = 'administrador'
        else:
            rol = perfil.rol

        respuesta = {
            'mensaje': 'Inicio de sesión exitoso.',
            'usuario': usuario.username,
            'rol': rol,
            'refresh': str(refresh),
            'access': str(refresh.access_token)
        }

        if codigos_recuperacion is not None:
            respuesta['codigos_recuperacion'] = codigos_recuperacion

        return Response(
            respuesta,
            status=status.HTTP_200_OK
        )


# =========================================================
# REGISTRO DE USUARIOS
# =========================================================

@extend_schema(
    tags=['Usuarios'],
    summary='Registrar usuario',
    description='Registra un cliente o profesional en ServiHome.',
    request=RegistroUsuarioSerializer,
    responses={
        201: OpenApiResponse(description='Usuario registrado correctamente.'),
        400: OpenApiResponse(description='Datos de registro inválidos.')
    }
)

@api_view(['GET'])
@permission_classes([AllowAny])

def verificar_email(request):
    token = request.query_params.get('token', '')

    if not token:
        return Response(
            {'error': 'Token no proporcionado.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        datos = signing.loads(
            token,
            salt='servihome.verificacion.email',
            max_age=86400
        )
    except (BadSignature, SignatureExpired):
        return Response(
            {'error': 'El enlace es inválido o ha vencido.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    if datos.get('proposito') != 'verificacion_email':
        return Response(
            {'error': 'Token inválido.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        with transaction.atomic():
            usuario = User.objects.select_for_update().get(
                pk=datos.get('usuario_id')
            )
            perfil = Perfil.objects.select_for_update().get(
                usuario=usuario
            )

            email = datos.get('email', '').strip().lower()

            if not email or perfil.email_pendiente.lower() != email:
                return Response(
                    {'error': 'El enlace ya fue utilizado o no corresponde.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if User.objects.filter(
                email__iexact=email
            ).exclude(pk=usuario.pk).exists():
                return Response(
                    {'error': 'Este correo ya está registrado.'},
                    status=status.HTTP_409_CONFLICT
                )

            usuario.email = email
            usuario.save(update_fields=['email'])

            perfil.email_verificado = True
            perfil.email_pendiente = ''
            perfil.save(update_fields=[
                'email_verificado',
                'email_pendiente'
            ])

    except (User.DoesNotExist, Perfil.DoesNotExist):
        return Response(
            {'error': 'Usuario no encontrado.'},
            status=status.HTTP_404_NOT_FOUND
        )

    return Response({
        'mensaje': 'Correo electrónico verificado correctamente.'
    })
@extend_schema(
    tags=['Usuarios'],
    summary='Registrar usuario',
    description='Registra un cliente o profesional en ServiHome.',
    request=RegistroUsuarioSerializer,
    responses={
        201: OpenApiResponse(description='Usuario registrado correctamente.'),
        400: OpenApiResponse(description='Datos de registro inválidos.')
    }
)
@api_view(['POST'])
@permission_classes([AllowAny])
def registrar_usuario(request):
    serializer = RegistroUsuarioSerializer(data=request.data)

    if serializer.is_valid():
        usuario = serializer.save()
        perfil = Perfil.objects.get(usuario=usuario)
        perfil.email_verificado = False
        perfil.email_pendiente = usuario.email
        perfil.save(
            update_fields=['email_verificado', 'email_pendiente']
        )

        enviar_verificacion_email(
            request,
            usuario,
            usuario.email
        )

        return Response(
            {
                'mensaje': 'Usuario registrado correctamente.',
                'usuario': {
                    'id': usuario.id,
                    'username': usuario.username,
                    'email': usuario.email,
                    'first_name': usuario.first_name,
                    'last_name': usuario.last_name,
                    'perfil': {
                        'id': perfil.id,
                        'rol': perfil.rol,
                        'telefono': perfil.telefono,
                        'direccion': perfil.direccion,
                        'disponible': perfil.disponible
                    }
                }
            },
            status=status.HTTP_201_CREATED
        )

    return Response(
        serializer.errors,
        status=status.HTTP_400_BAD_REQUEST
    )


# =========================================================
# ADMINISTRACIÓN DE PROFESIONALES
# =========================================================

@extend_schema(
    tags=['Administración de profesionales'],
    summary='Listar profesionales pendientes',
    description='Lista profesionales que están pendientes o en revisión administrativa.',
    responses={
        200: OpenApiResponse(
            response=inline_serializer(
                name='ProfesionalPendiente',
                many=True,
                fields={
                    'id': serializers.IntegerField(),
                    'usuario_id': serializers.IntegerField(),
                    'username': serializers.CharField(),
                    'email': serializers.EmailField(allow_blank=True),
                    'telefono': serializers.CharField(allow_blank=True),
                    'direccion': serializers.CharField(allow_blank=True),
                    'descripcion_profesional': serializers.CharField(allow_blank=True),
                    'experiencia_anos': serializers.IntegerField(),
                    'estado_verificacion': serializers.CharField(),
                    'disponible': serializers.BooleanField(),
                },
            ),
            description='Lista de profesionales pendientes de revisión.',
        ),
        403: OpenApiResponse(description='Se requieren permisos de administrador.'),
    },
)
@api_view(['GET'])
@permission_classes([IsAdminUser])
def listar_profesionales_pendientes(request):
    """Lista profesionales que esperan revisión administrativa."""

    perfiles = Perfil.objects.filter(
        rol='profesional',
        estado_verificacion__in=['pendiente', 'en_revision']
    ).select_related('usuario').order_by('id')

    resultados = []

    for perfil in perfiles:
        resultados.append({
            'id': perfil.id,
            'usuario_id': perfil.usuario_id,
            'username': perfil.usuario.username,
            'email': perfil.usuario.email,
            'telefono': perfil.telefono,
            'direccion': perfil.direccion,
            'descripcion_profesional': perfil.descripcion_profesional,
            'experiencia_anos': perfil.experiencia_anos,
            'estado_verificacion': perfil.estado_verificacion,
            'disponible': perfil.disponible,
        })

    return Response(resultados)


@extend_schema(
    tags=['Administración de profesionales'],
    summary='Aprobar o rechazar profesional',
    description='Actualiza el estado de verificación de un profesional.',
    request={
        'application/json': {
            'type': 'object',
            'properties': {
                'estado_verificacion': {
                    'type': 'string',
                    'enum': ['aprobado', 'rechazado'],
                },
            },
            'required': ['estado_verificacion'],
        },
    },
    responses={
        200: OpenApiResponse(
            response=inline_serializer(
                name='CambiarEstadoProfesionalRespuesta',
                fields={
                    'mensaje': serializers.CharField(),
                    'profesional_id': serializers.IntegerField(),
                    'estado_verificacion': serializers.CharField(),
                    'disponible': serializers.BooleanField(),
                },
            ),
            description='Estado del profesional actualizado.',
        ),
        400: OpenApiResponse(
            description='Estado inválido o profesional ya revisado.',
        ),
        403: OpenApiResponse(description='Se requieren permisos de administrador.'),
        404: OpenApiResponse(description='El profesional no existe.'),
    },
)
@api_view(['PATCH'])
@permission_classes([IsAdminUser])
def cambiar_estado_profesional(request, pk):
    """Aprueba o rechaza la verificación de un profesional."""

    nuevo_estado = request.data.get('estado_verificacion')

    if nuevo_estado not in ['aprobado', 'rechazado']:
        return Response(
            {
                'error': (
                    'El estado debe ser aprobado o rechazado.'
                )
            },
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        perfil = Perfil.objects.get(
            pk=pk,
            rol='profesional'
        )
    except Perfil.DoesNotExist:
        return Response(
            {'error': 'El profesional no existe.'},
            status=status.HTTP_404_NOT_FOUND
        )

    if perfil.estado_verificacion not in ['pendiente', 'en_revision']:
        return Response(
            {'error': 'Este profesional ya fue revisado.'},
            status=status.HTTP_400_BAD_REQUEST
        )
    if (
        nuevo_estado == 'aprobado'
        and perfil.estado_identidad != 'aprobado'
    ):
        return Response(
            {
                'error': (
                    'No se puede aprobar al profesional '
                    'sin tener su documento de identidad aprobado.'
                )
            },
            status=status.HTTP_400_BAD_REQUEST
        )

    perfil.estado_verificacion = nuevo_estado
    perfil.disponible = (nuevo_estado == 'aprobado')
    perfil.save(
        update_fields=['estado_verificacion', 'disponible']
    )

    return Response({
        'mensaje': 'Estado del profesional actualizado.',
        'profesional_id': perfil.id,
        'estado_verificacion': perfil.estado_verificacion,
        'disponible': perfil.disponible,
    })
@extend_schema(
    tags=['Profesionales'],
    summary='Activar o pausar disponibilidad',
    description='Permite al profesional cambiar su disponibilidad.',
    request={
        'application/json': {
            'type': 'object',
            'properties': {
                'disponible': {'type': 'boolean'}
            },
            'required': ['disponible']
        }
    }
)
@api_view(['PATCH'])
@permission_classes([IsAuthenticated])
def cambiar_disponibilidad(request):
    """Permite al profesional activar o pausar su disponibilidad."""

    try:
        perfil = request.user.perfil
    except Perfil.DoesNotExist:
        return Response(
            {'error': 'No se encontró el perfil del usuario.'},
            status=status.HTTP_404_NOT_FOUND
        )

    if perfil.rol != 'profesional':
        return Response(
            {'error': 'Solo los profesionales pueden cambiar su disponibilidad.'},
            status=status.HTTP_403_FORBIDDEN
        )

    if perfil.estado_verificacion != 'aprobado':
        return Response(
            {'error': 'Debes estar aprobado para activar tu disponibilidad.'},
            status=status.HTTP_403_FORBIDDEN
        )

    disponible = request.data.get('disponible')

    if not isinstance(disponible, bool):
        return Response(
            {'error': 'El campo disponible debe ser true o false.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    perfil.disponible = disponible
    perfil.save(update_fields=['disponible'])

    return Response({
        'mensaje': 'Disponibilidad actualizada correctamente.',
        'disponible': perfil.disponible
    })
@extend_schema(
    tags=['Profesionales'],
    summary='Listar profesionales disponibles por servicio',
    description=(
        'Permite a los clientes consultar profesionales disponibles '
        'con ofertas aprobadas para un servicio específico.'
    ),
    parameters=[
        OpenApiParameter(
            name='servicio_id',
            type=int,
            location=OpenApiParameter.QUERY,
            required=True,
            description='ID del servicio que desea contratar el cliente.'
        )
    ],
)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def listar_profesionales_disponibles(request):
    """Lista profesionales disponibles para un servicio específico."""

    try:
        perfil_cliente = request.user.perfil
    except Perfil.DoesNotExist:
        return Response(
            {'error': 'No se encontró el perfil del usuario.'},
            status=status.HTTP_404_NOT_FOUND
        )

    if perfil_cliente.rol != 'cliente':
        return Response(
            {'error': 'Solo los clientes pueden consultar profesionales.'},
            status=status.HTTP_403_FORBIDDEN
        )

    servicio_id = request.query_params.get('servicio_id')

    if not servicio_id:
        return Response(
            {'error': 'Debes proporcionar el parámetro servicio_id.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        servicio_id = int(servicio_id)

        if servicio_id <= 0:
            raise ValueError

    except (ValueError, TypeError):
        return Response(
            {'error': 'El servicio_id debe ser un número entero positivo.'},
            status=status.HTTP_400_BAD_REQUEST
        )

    ofertas = ServicioProfesional.objects.filter(
        servicio_id=servicio_id,
        estado_aprobacion='aprobado',
        profesional__rol='profesional',
        profesional__estado_verificacion='aprobado',
        profesional__estado_identidad='aprobado',
        profesional__disponible=True
    ).select_related(
        'profesional__usuario'
    ).order_by('precio')

    serializer = ProfesionalDisponibleSerializer(
        ofertas,
        many=True
    )

    return Response(serializer.data)
class MisDocumentosVerificacionAPIView(generics.ListCreateAPIView):
    serializer_class = DocumentoVerificacionSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        try:
            perfil = Perfil.objects.get(usuario=self.request.user)
        except Perfil.DoesNotExist:
            raise PermissionDenied(
                'Tu usuario no tiene un perfil configurado.'
            )

        if perfil.rol not in ['cliente', 'profesional']:
            raise PermissionDenied(
                'Tu rol no tiene acceso a documentos de verificación.'
            )

        return DocumentoVerificacion.objects.filter(
            perfil=perfil
        ).order_by('-fecha_subida')

    def perform_create(self, serializer):
        try:
            perfil = Perfil.objects.get(usuario=self.request.user)
        except Perfil.DoesNotExist:
            raise PermissionDenied(
                'Tu usuario no tiene un perfil configurado.'
            )

        if perfil.rol not in ['cliente', 'profesional']:
            raise PermissionDenied(
                'Tu rol no tiene permiso para subir documentos.'
            )

        tipo = serializer.validated_data['tipo']

        if perfil.rol == 'cliente' and tipo != 'identidad':
            raise ValidationError(
                'Los clientes solamente pueden subir documentos de identidad.'
            )

        serializer.save(perfil=perfil)
class DocumentoVerificacionDescargaAPIView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        documento = get_object_or_404(
            DocumentoVerificacion.objects.select_related(
                'perfil__usuario'
            ),
            pk=pk
        )

        # El propietario puede descargar su propio documento.
        perfil = getattr(request.user, 'perfil', None)

        es_propietario = (
            perfil is not None
            and perfil.rol in ['cliente', 'profesional']
            and documento.perfil.usuario_id == request.user.id
        )

        # El administrador necesita permiso específico.
        es_admin_autorizado = (
            request.user.is_staff
            and request.user.has_perm(
                'usuarios.view_documentoverificacion'
            )
        )

        if not es_propietario and not es_admin_autorizado:
            raise PermissionDenied(
                'No tienes permiso para descargar este documento.'
            )

        # Verificar que el archivo exista físicamente.
        if not documento.archivo or not documento.archivo.storage.exists(
            documento.archivo.name
        ):
            return Response(
                {'detail': 'El archivo no está disponible.'},
                status=status.HTTP_404_NOT_FOUND
            )

        nombre_archivo = documento.archivo.name.rsplit('/', 1)[-1]

        return FileResponse(
            documento.archivo.open('rb'),
            as_attachment=True,
            filename=nombre_archivo,
            content_type='application/octet-stream'
        )

class AdminDocumentosVerificacionAPIView(generics.ListAPIView):
    serializer_class = AdminDocumentoVerificacionSerializer
    permission_classes = [IsAdminUser, DjangoModelPermissions]

    def get_queryset(self):
        queryset = DocumentoVerificacion.objects.select_related(
            'perfil__usuario'
        ).order_by('-fecha_subida')

        estado = self.request.query_params.get('estado')

        if estado:
            queryset = queryset.filter(estado=estado)

        return queryset
class AdminDocumentoVerificacionDetailAPIView(generics.UpdateAPIView):
    queryset = DocumentoVerificacion.objects.select_related('perfil')
    serializer_class = AdminDocumentoVerificacionSerializer
    permission_classes = [IsAdminUser, DjangoModelPermissions]
    http_method_names = ['patch']


    def perform_update(self, serializer):
        documento = serializer.save()

        if documento.tipo == 'identidad':
            perfil = documento.perfil
            perfil.estado_identidad = documento.estado

            campos_actualizados = ['estado_identidad']

            if perfil.rol == 'profesional':
                perfil.estado_verificacion = documento.estado
                perfil.disponible = (
                    documento.estado == 'aprobado'
                )

                campos_actualizados.extend([
                    'estado_verificacion',
                    'disponible'
                ])

            perfil.save(update_fields=campos_actualizados)

class MiVerificacionAPIView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        perfil = Perfil.objects.get(usuario=request.user)

        documentos = DocumentoVerificacion.objects.filter(
            perfil=perfil
        ).order_by('-fecha_subida')

        return Response({
            'estado_verificacion': perfil.estado_verificacion,
            'estado_identidad': perfil.estado_identidad,
            'disponible': perfil.disponible,
            'documentos': DocumentoVerificacionSerializer(
                documentos,
                many=True
            ).data
        })

class MiPerfilAPIView(generics.RetrieveUpdateAPIView):
    serializer_class = MiPerfilSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ['get', 'patch', 'head', 'options']
    def get_object(self):
        try:
            perfil = Perfil.objects.select_related(
            'usuario'
        ).get(usuario=self.request.user)

        except Perfil.DoesNotExist:
            raise PermissionDenied(
            'Tu usuario no tiene un perfil configurado.'
        )

        return perfil