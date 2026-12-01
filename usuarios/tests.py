
import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest.mock import patch
from django.core.files.uploadedfile import SimpleUploadedFile

from usuarios.models import DocumentoVerificacion
import pyotp

from django.contrib.auth.models import User, Permission
from django.core.signing import SignatureExpired
from django.db import close_old_connections
from django.test import TestCase, TransactionTestCase

from rest_framework.test import APIClient

from usuarios.models import (
    DesafioLogin,
    CodigoRecuperacionMFA,
    DocumentoVerificacion
)

from usuarios.views import (
    validar_codigo_totp_unico,
    generar_codigos_recuperacion,
    generar_token_email
)


class LoginMFATests(TestCase):

    def setUp(self):
        self.client = APIClient()

        self.usuario = User.objects.create_user(
            username='usuario_prueba',
            email='prueba@servihome.test',
            password='PruebaBackend2026!'
        )

        self.url_login = '/api/usuarios/login/'
        self.url_mfa = '/api/usuarios/login/mfa/'

    def iniciar_sesion(
        self,
        username='usuario_prueba',
        password='PruebaBackend2026!'
    ):
        return self.client.post(
            self.url_login,
            {
                'username': username,
                'password': password
            },
            format='json'
        )

    # ==========================================
    # MÉTODOS AUXILIARES
    # ==========================================

    def activar_mfa(self):
        """Prepara un usuario con MFA activado."""

        perfil = self.usuario.perfil
        secret = pyotp.random_base32()

        perfil.set_totp_secret(secret)
        perfil.two_factor_enabled = True
        perfil.save()

        return perfil

    def crear_codigo_recuperacion(self):
        """Crea un código de recuperación para las pruebas."""

        codigo = 'ABCDEF0123456789ABCDEF0123456789'

        codigo_hash = hashlib.sha256(
            codigo.encode('utf-8')
        ).hexdigest()

        CodigoRecuperacionMFA.objects.create(
            usuario=self.usuario,
            codigo_hash=codigo_hash
        )

        return codigo

    def obtener_challenge(self):
        respuesta = self.iniciar_sesion()

        self.assertEqual(respuesta.status_code, 200)

        return respuesta.data['challenge']

    def test_login_bloquea_usuario_con_correo_no_verificado(self):
        perfil = self.usuario.perfil
        perfil.email_verificado = False
        perfil.email_pendiente = self.usuario.email
        perfil.save()

        respuesta = self.iniciar_sesion()

        self.assertEqual(respuesta.status_code, 403)
        self.assertIn('verificar tu correo', respuesta.data['error'])
        self.assertNotIn('challenge', respuesta.data)
        self.assertNotIn('access', respuesta.data)
        self.assertNotIn('refresh', respuesta.data)
    def test_quinto_fallo_de_contrasena_bloquea_cuenta(self):
        # Los primeros cinco intentos usan una contraseña incorrecta.
        for _ in range(5):
            respuesta = self.iniciar_sesion(
                password='ContrasenaIncorrecta123!'
            )
            self.assertEqual(respuesta.status_code, 401)

        # Incluso con la contraseña correcta, la cuenta está bloqueada.
        respuesta = self.iniciar_sesion()

        self.assertEqual(respuesta.status_code, 429)

    def test_veinte_fallos_desde_una_ip_bloquean_la_ip(self):
        # Simula veinte cuentas diferentes desde la misma IP.
        for indice in range(20):
            respuesta = self.iniciar_sesion(
                username=f'usuario_ip_{indice}',
                password='ContrasenaIncorrecta123!'
            )
            self.assertEqual(respuesta.status_code, 401)

        # Una cuenta válida también queda limitada desde esa IP.
        respuesta = self.iniciar_sesion()

        self.assertEqual(respuesta.status_code, 429)
    # ==========================================
    # PRUEBAS DE CÓDIGOS DE RECUPERACIÓN
    # ==========================================

    def test_generar_ocho_codigos_recuperacion(self):
        codigos = generar_codigos_recuperacion(self.usuario)

        self.assertEqual(len(codigos), 8)
        self.assertEqual(len(set(codigos)), 8)

        self.assertEqual(
            CodigoRecuperacionMFA.objects.filter(
                usuario=self.usuario
            ).count(),
            8
        )

    def test_codigos_recuperacion_son_almacenados_como_hash(self):
        codigos = generar_codigos_recuperacion(self.usuario)

        registros = CodigoRecuperacionMFA.objects.filter(
            usuario=self.usuario
        )

        hashes = list(
            registros.values_list('codigo_hash', flat=True)
        )

        for codigo in codigos:
            codigo_hash = hashlib.sha256(
                codigo.encode('utf-8')
            ).hexdigest()

            self.assertIn(codigo_hash, hashes)
            self.assertNotIn(codigo, hashes)

    def test_codigos_recuperacion_tienen_formato_correcto(self):
        codigos = generar_codigos_recuperacion(self.usuario)

        for codigo in codigos:
            self.assertEqual(len(codigo), 32)

            self.assertTrue(
                all(
                    caracter in '0123456789ABCDEF'
                    for caracter in codigo
                )
            )

    def test_generar_nuevos_codigos_invalida_los_anteriores(self):
        codigos_anteriores = generar_codigos_recuperacion(
            self.usuario
        )

        codigos_nuevos = generar_codigos_recuperacion(
            self.usuario
        )

        self.assertEqual(len(codigos_nuevos), 8)

        for codigo in codigos_anteriores:
            codigo_hash = hashlib.sha256(
                codigo.encode('utf-8')
            ).hexdigest()

            self.assertFalse(
                CodigoRecuperacionMFA.objects.filter(
                    usuario=self.usuario,
                    codigo_hash=codigo_hash
                ).exists()
            )

        for codigo in codigos_nuevos:
            codigo_hash = hashlib.sha256(
                codigo.encode('utf-8')
            ).hexdigest()

            self.assertTrue(
                CodigoRecuperacionMFA.objects.filter(
                    usuario=self.usuario,
                    codigo_hash=codigo_hash
                ).exists()
            )

    def test_generar_codigos_elimina_codigos_utilizados_y_no_utilizados(self):
        codigo = self.crear_codigo_recuperacion()

        codigo_hash = hashlib.sha256(
            codigo.encode('utf-8')
        ).hexdigest()

        CodigoRecuperacionMFA.objects.filter(
            usuario=self.usuario,
            codigo_hash=codigo_hash
        ).update(utilizado=True)

        # Se crea un segundo código que permanece sin utilizar.
        segundo_codigo = '1234567890ABCDEF1234567890ABCDEF'

        segundo_hash = hashlib.sha256(
            segundo_codigo.encode('utf-8')
        ).hexdigest()

        CodigoRecuperacionMFA.objects.create(
            usuario=self.usuario,
            codigo_hash=segundo_hash
        )

        nuevos = generar_codigos_recuperacion(self.usuario)

        self.assertEqual(len(nuevos), 8)

        registros = CodigoRecuperacionMFA.objects.filter(
            usuario=self.usuario
        )

        self.assertEqual(registros.count(), 8)

        self.assertFalse(
            registros.filter(utilizado=True).exists()
        )

        self.assertFalse(
            registros.filter(
                codigo_hash__in=[codigo_hash, segundo_hash]
            ).exists()
        )

    # ==========================================
    # INICIO DE SESIÓN CON CÓDIGO DE RECUPERACIÓN
    # ==========================================

    def test_login_correcto_con_codigo_recuperacion(self):
        self.activar_mfa()

        codigo = self.crear_codigo_recuperacion()
        challenge = self.obtener_challenge()

        respuesta = self.client.post(
            self.url_mfa,
            {
                'challenge': challenge,
                'codigo': codigo
            },
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('access', respuesta.data)
        self.assertIn('refresh', respuesta.data)

        registro = CodigoRecuperacionMFA.objects.get(
            usuario=self.usuario
        )

        self.assertTrue(registro.utilizado)
        self.assertIsNotNone(registro.fecha_uso)

    def test_codigo_recuperacion_no_se_puede_reutilizar(self):
        self.activar_mfa()

        codigo = self.crear_codigo_recuperacion()

        primer_challenge = self.obtener_challenge()

        primera_respuesta = self.client.post(
            self.url_mfa,
            {
                'challenge': primer_challenge,
                'codigo': codigo
            },
            format='json'
        )

        self.assertEqual(primera_respuesta.status_code, 200)

        segundo_challenge = self.obtener_challenge()

        segunda_respuesta = self.client.post(
            self.url_mfa,
            {
                'challenge': segundo_challenge,
                'codigo': codigo
            },
            format='json'
        )

        self.assertEqual(segunda_respuesta.status_code, 400)

        registro = CodigoRecuperacionMFA.objects.get(
            usuario=self.usuario
        )

        self.assertTrue(registro.utilizado)

    def test_codigo_recuperacion_no_utilizado_no_se_consume_si_es_incorrecto(self):
        self.activar_mfa()

        self.crear_codigo_recuperacion()
        challenge = self.obtener_challenge()

        respuesta = self.client.post(
            self.url_mfa,
            {
                'challenge': challenge,
                'codigo': 'FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF'
            },
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)

        registro = CodigoRecuperacionMFA.objects.get(
            usuario=self.usuario
        )

        self.assertFalse(registro.utilizado)
        self.assertIsNone(registro.fecha_uso)

    def test_codigo_recuperacion_incorrecto_incrementa_intentos(self):
        self.activar_mfa()

        challenge = self.obtener_challenge()

        for intento in range(1, 5):
            respuesta = self.client.post(
                self.url_mfa,
                {
                    'challenge': challenge,
                    'codigo': 'FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF'
                },
                format='json'
            )

            self.assertEqual(respuesta.status_code, 400)
            self.assertEqual(
                respuesta.data['intentos_restantes'],
                5 - intento
            )

        desafio = DesafioLogin.objects.get(
            usuario=self.usuario
        )

        self.assertEqual(desafio.intentos_fallidos, 4)
        self.assertFalse(desafio.bloqueado)

    def test_quinto_codigo_recuperacion_incorrecto_bloquea_desafio(self):
        self.activar_mfa()

        challenge = self.obtener_challenge()

        for _ in range(5):
            respuesta = self.client.post(
                self.url_mfa,
                {
                    'challenge': challenge,
                    'codigo': 'FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF'
                },
                format='json'
            )

        self.assertEqual(respuesta.status_code, 401)

        desafio = DesafioLogin.objects.get(
            usuario=self.usuario
        )

        self.assertEqual(desafio.intentos_fallidos, 5)
        self.assertTrue(desafio.bloqueado)

    def test_codigo_recuperacion_no_funciona_sin_mfa_activo(self):
        codigo = self.crear_codigo_recuperacion()
        challenge = self.obtener_challenge()

        respuesta = self.client.post(
            self.url_mfa,
            {
                'challenge': challenge,
                'codigo': codigo
            },
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)

        registro = CodigoRecuperacionMFA.objects.get(
            usuario=self.usuario
        )

        self.assertFalse(registro.utilizado)


    def test_codigo_recuperacion_mal_formado_es_rechazado(self):
        self.activar_mfa()

        challenge = self.obtener_challenge()

        codigos_invalidos = [
            '12345',
            '1234567',
            'ABCDEF',
            'G' * 32,
            'A' * 31,
            'A' * 33,
            'A' * 32 + '!'
        ]

        for indice, codigo in enumerate(codigos_invalidos):
            respuesta = self.client.post(
                self.url_mfa,
                {
                    'challenge': challenge,
                    'codigo': codigo
                },
                format='json'
            )

            if indice < 4:
                self.assertEqual(respuesta.status_code, 400)
            else:
                self.assertEqual(respuesta.status_code, 401)


    def test_login_totp_no_genera_codigos_nuevos_si_mfa_ya_esta_activo(self):
        self.activar_mfa()

        generar_codigos_recuperacion(self.usuario)

        cantidad_anterior = CodigoRecuperacionMFA.objects.filter(
            usuario=self.usuario
        ).count()

        challenge = self.obtener_challenge()

        with patch(
            'usuarios.views.validar_codigo_totp_unico',
            return_value=True
        ):
            respuesta = self.client.post(
                self.url_mfa,
                {
                    'challenge': challenge,
                    'codigo': '123456'
                },
                format='json'
            )

        self.assertEqual(respuesta.status_code, 200)

        self.assertNotIn(
            'codigos_recuperacion',
            respuesta.data
        )

        self.assertEqual(
            CodigoRecuperacionMFA.objects.filter(
                usuario=self.usuario
            ).count(),
            cantidad_anterior
        )

    @patch(
        'usuarios.views.validar_codigo_totp_unico',
        return_value=True
    )
    def test_primera_activacion_mfa_entrega_ocho_codigos(self, mock_validar):
        respuesta_login = self.iniciar_sesion()
        challenge = respuesta_login.data['challenge']

        respuesta = self.client.post(
            self.url_mfa,
            {
                'challenge': challenge,
                'codigo': '123456'
            },
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)

        self.assertIn(
            'codigos_recuperacion',
            respuesta.data
        )

        codigos = respuesta.data['codigos_recuperacion']

        self.assertEqual(len(codigos), 8)
        self.assertEqual(len(set(codigos)), 8)

        self.assertEqual(
            CodigoRecuperacionMFA.objects.filter(
                usuario=self.usuario
            ).count(),
            8
        )

        perfil = self.usuario.perfil
        perfil.refresh_from_db()

        self.assertTrue(perfil.two_factor_enabled)

    # ==========================================
    # PRUEBAS GENERALES DE INICIO DE SESIÓN
    # ==========================================

    def test_login_campos_vacios(self):
        respuesta = self.client.post(
            self.url_login,
            {},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)

    def test_login_usuario_inexistente(self):
        respuesta = self.iniciar_sesion(
            username='usuario_inexistente'
        )

        self.assertEqual(respuesta.status_code, 401)

    def test_login_contrasena_incorrecta(self):
        respuesta = self.iniciar_sesion(
            password='ContrasenaIncorrecta'
        )

        self.assertEqual(respuesta.status_code, 401)

    def test_login_solicita_configuracion_mfa(self):
        respuesta = self.iniciar_sesion()

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.data['mfa_setup_required'])
        self.assertIn('challenge', respuesta.data)
        self.assertIn('codigo_qr', respuesta.data)

    def test_login_usuario_con_mfa_activo(self):
        perfil = self.usuario.perfil

        secret = pyotp.random_base32()
        perfil.set_totp_secret(secret)
        perfil.two_factor_enabled = True
        perfil.save()

        respuesta = self.iniciar_sesion()

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.data['mfa_required'])
        self.assertIn('challenge', respuesta.data)
    @patch(
        'usuarios.views.validar_codigo_totp_unico',
        return_value=True
    )
    def test_mfa_exitoso_reinicia_intentos_de_cuenta(self, mock_validar):
        perfil = self.usuario.perfil
        secret = pyotp.random_base32()
        perfil.set_totp_secret(secret)
        perfil.two_factor_enabled = True
        perfil.save()

        # Registrar intentos fallidos previos.
        from usuarios.views import registrar_fallo_autenticacion

        for _ in range(3):
            registrar_fallo_autenticacion(
                'cuenta',
                self.usuario.username
            )

        respuesta_login = self.iniciar_sesion()
        self.assertEqual(respuesta_login.status_code, 200)

        respuesta_mfa = self.client.post(
            self.url_mfa,
            {
                'challenge': respuesta_login.data['challenge'],
                'codigo': '123456'
            },
            format='json'
        )

        self.assertEqual(respuesta_mfa.status_code, 200)
        self.assertIn('access', respuesta_mfa.data)
        self.assertIn('refresh', respuesta_mfa.data)

        from usuarios.models import IntentoAutenticacion
        clave = __import__('hashlib').sha256(
            f'servihome:cuenta:{self.usuario.username.lower()}'.encode('utf-8')
        ).hexdigest()

        self.assertFalse(
            IntentoAutenticacion.objects.filter(
                tipo='cuenta',
                clave=clave
            ).exists()
        )
    def test_verificacion_codigo_incorrecto(self):
        respuesta_login = self.iniciar_sesion()
        challenge = respuesta_login.data['challenge']

        respuesta = self.client.post(
            self.url_mfa,
            {
                'challenge': challenge,
                'codigo': '000000'
            },
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)

    @patch(
        'usuarios.views.validar_codigo_totp_unico',
        return_value=False
    )
    def test_cuatro_codigos_incorrectos_no_bloquean(self, mock_validar):
        respuesta_login = self.iniciar_sesion()
        challenge = respuesta_login.data['challenge']

        for _ in range(4):
            respuesta = self.client.post(
                self.url_mfa,
                {
                    'challenge': challenge,
                    'codigo': '000000'
                },
                format='json'
            )

            self.assertEqual(respuesta.status_code, 400)

        desafio = DesafioLogin.objects.get(
            usuario=self.usuario
        )

        self.assertEqual(desafio.intentos_fallidos, 4)
        self.assertFalse(desafio.bloqueado)
        self.assertFalse(desafio.consumido)

    @patch(
        'usuarios.views.validar_codigo_totp_unico',
        return_value=False
    )
    def test_quinto_codigo_incorrecto_bloquea_desafio(self, mock_validar):
        respuesta_login = self.iniciar_sesion()
        challenge = respuesta_login.data['challenge']

        for _ in range(5):
            respuesta = self.client.post(
                self.url_mfa,
                {
                    'challenge': challenge,
                    'codigo': '000000'
                },
                format='json'
            )

        self.assertEqual(respuesta.status_code, 401)

        desafio = DesafioLogin.objects.get(
            usuario=self.usuario
        )

        self.assertEqual(desafio.intentos_fallidos, 5)
        self.assertTrue(desafio.bloqueado)

    @patch(
        'usuarios.views.validar_codigo_totp_unico',
        return_value=False
    )
    def test_fallos_mfa_tambien_bloquean_cuenta(self, mock_validar):
        perfil = self.usuario.perfil
        secret = pyotp.random_base32()
        perfil.set_totp_secret(secret)
        perfil.two_factor_enabled = True
        perfil.save()

        for _ in range(5):
            respuesta_login = self.iniciar_sesion()
            self.assertEqual(respuesta_login.status_code, 200)

            respuesta_mfa = self.client.post(
                self.url_mfa,
                {
                    'challenge': respuesta_login.data['challenge'],
                    'codigo': '000000'
                },
                format='json'
            )

            self.assertEqual(respuesta_mfa.status_code, 400)

        respuesta_bloqueada = self.iniciar_sesion()
        self.assertEqual(respuesta_bloqueada.status_code, 429)
    @patch(
        'usuarios.views.validar_codigo_totp_unico',
        return_value=False
    )
    def test_sexto_intento_no_incrementa_contador(self, mock_validar):
        respuesta_login = self.iniciar_sesion()
        challenge = respuesta_login.data['challenge']

        datos = {
            'challenge': challenge,
            'codigo': '000000'
        }

        for _ in range(5):
            self.client.post(
                self.url_mfa,
                datos,
                format='json'
            )

        desafio = DesafioLogin.objects.get(
            usuario=self.usuario
        )

        self.assertEqual(desafio.intentos_fallidos, 5)
        self.assertTrue(desafio.bloqueado)

        sexta_respuesta = self.client.post(
            self.url_mfa,
            datos,
            format='json'
        )

        self.assertEqual(sexta_respuesta.status_code, 401)

        desafio.refresh_from_db()

        self.assertEqual(desafio.intentos_fallidos, 5)
        self.assertTrue(desafio.bloqueado)

    @patch(
        'usuarios.views.validar_codigo_totp_unico',
        return_value=True
    )
    def test_verificacion_correcta_entrega_jwt(self, mock_validar):
        respuesta_login = self.iniciar_sesion()
        challenge = respuesta_login.data['challenge']

        respuesta = self.client.post(
            self.url_mfa,
            {
                'challenge': challenge,
                'codigo': '123456'
            },
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('access', respuesta.data)
        self.assertIn('refresh', respuesta.data)

        self.assertEqual(
            respuesta.data['usuario'],
            'usuario_prueba'
        )

        self.usuario.perfil.refresh_from_db()
        self.assertTrue(self.usuario.perfil.two_factor_enabled)

    def test_verificacion_sin_challenge(self):
        respuesta = self.client.post(
            self.url_mfa,
            {'codigo': '123456'},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)

    def test_codigo_totp_no_se_puede_reutilizar(self):
        perfil = self.usuario.perfil

        secret = pyotp.random_base32()
        perfil.set_totp_secret(secret)
        perfil.save()

        totp = pyotp.TOTP(secret)

        instante = datetime(
            2026, 1, 1, 12, 0, 0,
            tzinfo=timezone.utc
        )

        codigo = totp.at(instante.timestamp())

        with patch(
            'usuarios.views.timezone.now',
            return_value=instante
        ):
            primera_validacion = validar_codigo_totp_unico(
                perfil,
                codigo
            )

            segunda_validacion = validar_codigo_totp_unico(
                perfil,
                codigo
            )

        self.assertTrue(primera_validacion)
        self.assertFalse(segunda_validacion)

    @patch(
        'usuarios.views.signing.loads',
        side_effect=SignatureExpired
    )
    def test_verificacion_desafio_vencido(self, mock_loads):
        respuesta = self.client.post(
            self.url_mfa,
            {
                'challenge': 'desafio_de_prueba',
                'codigo': '123456'
            },
            format='json'
        )

        self.assertEqual(respuesta.status_code, 401)
        self.assertIn(
            'caducado',
            respuesta.data['error'].lower()
        )

    @patch(
        'usuarios.views.validar_codigo_totp_unico',
        return_value=True
    )
    def test_challenge_no_se_puede_reutilizar(self, mock_validar):
        respuesta_login = self.iniciar_sesion()
        challenge = respuesta_login.data['challenge']

        datos = {
            'challenge': challenge,
            'codigo': '123456'
        }

        primera_respuesta = self.client.post(
            self.url_mfa,
            datos,
            format='json'
        )

        self.assertEqual(primera_respuesta.status_code, 200)

        segunda_respuesta = self.client.post(
            self.url_mfa,
            datos,
            format='json'
        )

        self.assertEqual(segunda_respuesta.status_code, 401)

        self.assertIn(
            'utilizado',
            segunda_respuesta.data['error'].lower()
        )

        desafio = DesafioLogin.objects.get(
            usuario=self.usuario
        )

        self.assertTrue(desafio.consumido)

    def test_challenge_no_registrado_es_rechazado(self):
        from django.core import signing

        challenge = signing.dumps(
            {'user_id': self.usuario.pk},
            salt='servihome.mfa.login'
        )

        respuesta = self.client.post(
            self.url_mfa,
            {
                'challenge': challenge,
                'codigo': '123456'
            },
            format='json'
        )

        self.assertEqual(respuesta.status_code, 401)


class LoginMFAConcurrenciaTests(TransactionTestCase):

    def setUp(self):
        self.usuario = User.objects.create_user(
            username='usuario_concurrencia',
            email='concurrencia@servihome.test',
            password='PruebaBackend2026!'
        )

        self.url_login = '/api/usuarios/login/'
        self.url_mfa = '/api/usuarios/login/mfa/'

    def test_dos_solicitudes_simultaneas_solo_permiten_un_login(self):
        cliente_login = APIClient()

        respuesta_login = cliente_login.post(
            self.url_login,
            {
                'username': 'usuario_concurrencia',
                'password': 'PruebaBackend2026!'
            },
            format='json'
        )

        self.assertEqual(respuesta_login.status_code, 200)

        challenge = respuesta_login.data['challenge']

        perfil = self.usuario.perfil
        perfil.refresh_from_db()

        secret = perfil.get_totp_secret()

        instante = datetime.now(timezone.utc)

        totp = pyotp.TOTP(secret)
        codigo = totp.at(instante.timestamp())

        self.assertTrue(
            totp.verify(
                codigo,
                for_time=instante.timestamp()
            )
        )

        barrera = threading.Barrier(2)

        def realizar_solicitud():
            close_old_connections()

            try:
                cliente = APIClient()

                datos = {
                    'challenge': challenge,
                    'codigo': codigo
                }

                barrera.wait(timeout=15)

                return cliente.post(
                    self.url_mfa,
                    datos,
                    format='json'
                )

            finally:
                close_old_connections()

        with patch(
            'usuarios.views.timezone.now',
            return_value=instante
        ):
            with ThreadPoolExecutor(max_workers=2) as executor:
                futuro_1 = executor.submit(realizar_solicitud)
                futuro_2 = executor.submit(realizar_solicitud)

                respuesta_1 = futuro_1.result(timeout=30)
                respuesta_2 = futuro_2.result(timeout=30)

        codigos_respuesta = [
            respuesta_1.status_code,
            respuesta_2.status_code
        ]

        self.assertEqual(codigos_respuesta.count(200), 1)
        self.assertEqual(codigos_respuesta.count(401), 1)

        respuestas_exitosas = [
            respuesta
            for respuesta in [respuesta_1, respuesta_2]
            if respuesta.status_code == 200
        ]

        self.assertIn('access', respuestas_exitosas[0].data)
        self.assertIn('refresh', respuestas_exitosas[0].data)

        desafio = DesafioLogin.objects.get(
            usuario=self.usuario
        )

        self.assertTrue(desafio.consumido)

        perfil.refresh_from_db()

        self.assertIsNotNone(perfil.last_otp_at)
class AdministracionProfesionalesTests(TestCase):

    def setUp(self):
        self.client = APIClient()

        # Administrador
        self.usuario_admin = User.objects.create_user(
            username='admin_test',
            email='admin@servihome.test',
            password='ClaveAdmin123!',
            is_staff=True
        )
        permisos = Permission.objects.filter(
            content_type__app_label='usuarios',
            codename__in=[
                'view_documentoverificacion',
                'change_documentoverificacion'
            ]
        )

        self.usuario_admin.user_permissions.set(permisos)
        permiso_ver = Permission.objects.get(
            content_type__app_label='usuarios',
            codename='view_documentoverificacion'
        )

        self.usuario_admin.user_permissions.add(permiso_ver)

        # Usuario normal
        self.usuario_normal = User.objects.create_user(
            username='usuario_normal_test',
            password='ClaveNormal123!'
        )

        # Profesional pendiente
        self.usuario_profesional = User.objects.create_user(
            username='profesional_pendiente_test',
            email='profesional@servihome.test',
            password='ClaveProfesional123!'
        )

        self.perfil_profesional = self.usuario_profesional.perfil
        self.perfil_profesional.rol = 'profesional'
        self.perfil_profesional.estado_identidad = 'aprobado'
        self.perfil_profesional.estado_verificacion = 'pendiente'
        self.perfil_profesional.disponible = False
        self.perfil_profesional.save()

        self.url_lista = '/api/usuarios/admin/profesionales/'
        self.url_estado = (
            f'/api/usuarios/admin/profesionales/'
            f'{self.perfil_profesional.pk}/'
        )
    def test_profesional_pendiente_puede_subir_documento_identidad(self):
        self.client.force_authenticate(
            user=self.usuario_profesional
        )

        archivo = SimpleUploadedFile(
            'identidad.pdf',
            b'%PDF-1.4 contenido de prueba',
            content_type='application/pdf'
        )

        respuesta = self.client.post(
            '/api/usuarios/mis-documentos/',
            {
                'tipo': 'identidad',
                'archivo': archivo
            },
            format='multipart'
        )

        self.assertEqual(respuesta.status_code, 201)

        self.assertTrue(
            DocumentoVerificacion.objects.filter(
                perfil=self.perfil_profesional,
                tipo='identidad'
            ).exists()
        )

    def test_aprobar_documento_identidad_aprueba_profesional(self):
        documento = DocumentoVerificacion.objects.create(
            perfil=self.perfil_profesional,
            tipo='identidad',
            archivo=SimpleUploadedFile(
                'identidad.pdf',
                b'%PDF-1.4 contenido de prueba',
                content_type='application/pdf'
            )
        )

        self.client.force_authenticate(user=self.usuario_admin)

        respuesta = self.client.patch(
            f'/api/usuarios/admin/documentos/{documento.pk}/',
            {'estado': 'aprobado'},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)

        self.perfil_profesional.refresh_from_db()

        self.assertEqual(
            self.perfil_profesional.estado_identidad,
            'aprobado'
        )
        self.assertEqual(
            self.perfil_profesional.estado_verificacion,
            'aprobado'
        )
        self.assertTrue(self.perfil_profesional.disponible)

    def test_rechazar_documento_identidad_rechaza_profesional(self):
        documento = DocumentoVerificacion.objects.create(
            perfil=self.perfil_profesional,
            tipo='identidad',
            archivo=SimpleUploadedFile(
                'identidad.pdf',
                b'%PDF-1.4 contenido de prueba',
                content_type='application/pdf'
            )
        )

        self.client.force_authenticate(user=self.usuario_admin)

        respuesta = self.client.patch(
            f'/api/usuarios/admin/documentos/{documento.pk}/',
            {'estado': 'rechazado'},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)

        self.perfil_profesional.refresh_from_db()

        self.assertEqual(
            self.perfil_profesional.estado_identidad,
            'rechazado'
        )
        self.assertEqual(
            self.perfil_profesional.estado_verificacion,
            'rechazado'
        )
        self.assertFalse(self.perfil_profesional.disponible)

    def test_usuario_normal_no_puede_listar_profesionales_pendientes(self):
        self.client.force_authenticate(user=self.usuario_normal)

        respuesta = self.client.get(self.url_lista)

        self.assertEqual(respuesta.status_code, 403)

    def test_usuario_normal_no_puede_aprobar_profesional(self):
        self.client.force_authenticate(user=self.usuario_normal)

        respuesta = self.client.patch(
            self.url_estado,
            {'estado_verificacion': 'aprobado'},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 403)

        self.perfil_profesional.refresh_from_db()
        self.assertEqual(
            self.perfil_profesional.estado_verificacion,
            'pendiente'
        )

    def test_administrador_puede_listar_profesionales_pendientes(self):
        self.client.force_authenticate(user=self.usuario_admin)

        respuesta = self.client.get(self.url_lista)

        self.assertEqual(respuesta.status_code, 200)

        ids = [item['id'] for item in respuesta.data]

        self.assertIn(self.perfil_profesional.pk, ids)

    def test_administrador_puede_aprobar_profesional(self):
        self.client.force_authenticate(user=self.usuario_admin)

        respuesta = self.client.patch(
            self.url_estado,
            {'estado_verificacion': 'aprobado'},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)

        self.perfil_profesional.refresh_from_db()

        self.assertEqual(
            self.perfil_profesional.estado_verificacion,
            'aprobado'
        )

        # La aprobación  activa automáticamente la disponibilidad.
        self.assertTrue(self.perfil_profesional.disponible)

    def test_administrador_puede_rechazar_profesional(self):
        self.client.force_authenticate(user=self.usuario_admin)

        respuesta = self.client.patch(
            self.url_estado,
            {'estado_verificacion': 'rechazado'},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)

        self.perfil_profesional.refresh_from_db()

        self.assertEqual(
            self.perfil_profesional.estado_verificacion,
            'rechazado'
        )

        self.assertFalse(self.perfil_profesional.disponible)

    def test_no_se_puede_aprobar_un_profesional_ya_revisado(self):
        self.perfil_profesional.estado_verificacion = 'aprobado'
        self.perfil_profesional.save(
            update_fields=['estado_verificacion']
        )

        self.client.force_authenticate(user=self.usuario_admin)

        respuesta = self.client.patch(
            self.url_estado,
            {'estado_verificacion': 'rechazado'},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)

    def test_no_se_acepta_un_estado_de_verificacion_invalido(self):
        self.client.force_authenticate(user=self.usuario_admin)

        respuesta = self.client.patch(
            self.url_estado,
            {'estado_verificacion': 'en_revision'},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)
    def test_profesional_pendiente_puede_consultar_su_verificacion(self):
        self.client.force_authenticate(
        user=self.usuario_profesional
    )

        respuesta = self.client.get(
            '/api/usuarios/mi-verificacion/'
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.data['estado_verificacion'],
            'pendiente'
        )
        self.assertIn('estado_identidad', respuesta.data)
        self.assertIn('disponible', respuesta.data)
        self.assertIn('documentos', respuesta.data)


def test_profesional_pendiente_puede_consultar_su_perfil(self):
    self.client.force_authenticate(
        user=self.usuario_profesional
    )

    respuesta = self.client.get(
        '/api/usuarios/perfil/'
    )

    self.assertEqual(respuesta.status_code, 200)


def test_profesional_pendiente_puede_modificar_su_perfil(self):
    self.client.force_authenticate(
        user=self.usuario_profesional
    )

    respuesta = self.client.patch(
        '/api/usuarios/perfil/',
        {'telefono': '3001234567'},
        format='json'
    )

    self.assertEqual(respuesta.status_code, 200)
class RegistroUsuarioTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.url_registro = '/api/usuarios/registro/'

        self.datos_registro = {
            'username': 'nuevo_usuario',
            'email': 'nuevo@servihome.test',
            'password': 'RegistroSeguro2026!',
            'first_name': 'Usuario',
            'last_name': 'Prueba',
            'rol': 'cliente',
        }

    def test_registro_exitoso_con_correo(self):
        respuesta = self.client.post(
            self.url_registro,
            self.datos_registro,
            format='json'
        )

        self.assertEqual(respuesta.status_code, 201)
        self.assertTrue(
            User.objects.filter(
                username='nuevo_usuario',
                email='nuevo@servihome.test'
            ).exists()
        )

    def test_registro_sin_correo_es_rechazado(self):
        datos = self.datos_registro.copy()
        datos.pop('email')

        respuesta = self.client.post(
            self.url_registro,
            datos,
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(
            User.objects.filter(username='nuevo_usuario').exists()
        )

    def test_registro_con_correo_vacio_es_rechazado(self):
        datos = self.datos_registro.copy()
        datos['email'] = ''

        respuesta = self.client.post(
            self.url_registro,
            datos,
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)

    def test_registro_con_correo_invalido_es_rechazado(self):
        datos = self.datos_registro.copy()
        datos['email'] = 'correo_invalido'

        respuesta = self.client.post(
            self.url_registro,
            datos,
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)

    def test_registro_con_correo_duplicado_es_rechazado(self):
        User.objects.create_user(
            username='usuario_existente',
            email='nuevo@servihome.test',
            password='ClaveExistente2026!'
        )

        respuesta = self.client.post(
            self.url_registro,
            self.datos_registro,
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(
            User.objects.filter(username='nuevo_usuario').exists()
        )
    def preparar_verificacion(self):
        usuario = User.objects.get(username='nuevo_usuario')
        perfil = usuario.perfil

        perfil.email_verificado = False
        perfil.email_pendiente = usuario.email
        perfil.save()

        token = generar_token_email(
            usuario.id,
            usuario.email
        )

        return usuario, perfil, token

    def test_verificacion_email_token_valido(self):
        respuesta_registro = self.client.post(
            self.url_registro,
            self.datos_registro,
            format='json'
        )
        self.assertEqual(respuesta_registro.status_code, 201)

        usuario, perfil, token = self.preparar_verificacion()

        respuesta = self.client.get(
            '/api/usuarios/email/verificar/',
            {'token': token}
        )

        self.assertEqual(respuesta.status_code, 200)

        perfil.refresh_from_db()
        self.assertTrue(perfil.email_verificado)
        self.assertEqual(perfil.email_pendiente, '')

    def test_verificacion_email_no_permite_reutilizar_token(self):
        self.client.post(
            self.url_registro,
            self.datos_registro,
            format='json'
        )

        usuario, perfil, token = self.preparar_verificacion()

        primera = self.client.get(
            '/api/usuarios/email/verificar/',
            {'token': token}
        )
        segunda = self.client.get(
            '/api/usuarios/email/verificar/',
            {'token': token}
        )

        self.assertEqual(primera.status_code, 200)
        self.assertEqual(segunda.status_code, 400)

    @patch(
        'usuarios.views.signing.loads',
        side_effect=SignatureExpired
    )
    def test_verificacion_email_token_vencido(self, mock_loads):
        respuesta = self.client.get(
            '/api/usuarios/email/verificar/',
            {'token': 'token-vencido'}
        )

        self.assertEqual(respuesta.status_code, 400)
    @patch('servicios.notificaciones.enviar_correo')
    def test_registro_solicita_envio_de_verificacion(self, mock_enviar):
        mock_enviar.return_value = True

        respuesta = self.client.post(
            self.url_registro,
            self.datos_registro,
            format='json'
        )

        self.assertEqual(respuesta.status_code, 201)
        mock_enviar.assert_called_once()

        destinatario = mock_enviar.call_args.args[0]
        asunto = mock_enviar.call_args.args[1]
        mensaje = mock_enviar.call_args.args[2]

        self.assertEqual(destinatario, 'nuevo@servihome.test')
        self.assertIn('Verifica tu correo', asunto)
        self.assertIn('/api/usuarios/email/verificar/', mensaje)
class CambiarDisponibilidadTests(TestCase):

    def setUp(self):
        self.client = APIClient()

        self.usuario_profesional = User.objects.create_user(
            username='profesional_disponibilidad',
            password='ClaveProfesional123!'
        )

        self.perfil_profesional = self.usuario_profesional.perfil
        self.perfil_profesional.rol = 'profesional'
        self.perfil_profesional.estado_identidad = 'aprobado'
        self.perfil_profesional.estado_verificacion = 'aprobado'
        self.perfil_profesional.disponible = False
        self.perfil_profesional.save()

        self.url = '/api/usuarios/disponibilidad/'

    def test_profesional_puede_activar_disponibilidad(self):
        self.client.force_authenticate(
            user=self.usuario_profesional
        )

        respuesta = self.client.patch(
            self.url,
            {'disponible': True},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)

        self.perfil_profesional.refresh_from_db()
        self.assertTrue(self.perfil_profesional.disponible)

    def test_profesional_puede_pausar_disponibilidad(self):
        self.perfil_profesional.disponible = True
        self.perfil_profesional.save()

        self.client.force_authenticate(
            user=self.usuario_profesional
        )

        respuesta = self.client.patch(
            self.url,
            {'disponible': False},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)

        self.perfil_profesional.refresh_from_db()
        self.assertFalse(self.perfil_profesional.disponible)

    def test_cliente_no_puede_cambiar_disponibilidad(self):
        usuario_cliente = User.objects.create_user(
            username='cliente_disponibilidad',
            password='ClaveCliente123!'
        )

        self.client.force_authenticate(user=usuario_cliente)

        respuesta = self.client.patch(
            self.url,
            {'disponible': True},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 403)

    def test_profesional_no_aprobado_no_puede_activar(self):
        self.perfil_profesional.estado_verificacion = 'pendiente'
        self.perfil_profesional.save()

        self.client.force_authenticate(
            user=self.usuario_profesional
        )

        respuesta = self.client.patch(
            self.url,
            {'disponible': True},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 403)

    def test_usuario_sin_perfil_recibe_error(self):
        usuario = User.objects.create_user(
            username='sin_perfil_disponibilidad',
            password='ClaveUsuario123!'
        )
        usuario.perfil.delete()

        usuario = User.objects.get(pk=usuario.pk)

        self.client.force_authenticate(user=usuario)

        respuesta = self.client.patch(
            self.url,
            {'disponible': True},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_rechaza_valor_no_booleano(self):
        self.client.force_authenticate(
            user=self.usuario_profesional
        )

        respuesta = self.client.patch(
            self.url,
            {'disponible': 'si'},
            format='json'
        )

        self.assertEqual(respuesta.status_code, 400)

class DocumentoVerificacionDescargaTests(TestCase):

    def setUp(self):
        self.client = APIClient()

        # Propietario del documento
        self.usuario_propietario = User.objects.create_user(
            username='propietario_doc',
            email='propietario@servihome.test',
            password='ClavePropietario123!'
        )

        # Otro usuario
        self.otro_usuario = User.objects.create_user(
            username='otro_usuario_doc',
            email='otro@servihome.test',
            password='ClaveOtro123!'
        )

        # Administrador
        self.usuario_admin = User.objects.create_user(
            username='admin_doc',
            email='admin_doc@servihome.test',
            password='ClaveAdmin123!',
            is_staff=True
        )
        permiso_ver = Permission.objects.get(
            content_type__app_label='usuarios',
            codename='view_documentoverificacion'
        )
        self.usuario_admin.user_permissions.add(permiso_ver)

        self.documento = DocumentoVerificacion.objects.create(
            perfil=self.usuario_propietario.perfil,
            tipo='identidad',
            archivo=SimpleUploadedFile(
                'documento.pdf',
                b'%PDF-1.4 contenido de prueba',
                content_type='application/pdf'
            )
        )

        self.url = (
            f'/api/usuarios/documentos/'
            f'{self.documento.pk}/descargar/'
        )

    def test_propietario_puede_descargar_documento(self):
        self.client.force_authenticate(
            user=self.usuario_propietario
        )

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta['Content-Disposition'].split(';')[0],
            'attachment'
        )

    def test_otro_usuario_no_puede_descargar_documento(self):
        self.client.force_authenticate(user=self.otro_usuario)

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 403)

    def test_administrador_puede_descargar_documento(self):
        self.client.force_authenticate(user=self.usuario_admin)

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 200)
    def test_staff_sin_permiso_no_puede_descargar_documento(self):
        usuario_staff = User.objects.create_user(
            username='staff_sin_permiso',
            password='ClaveStaff123!',
            is_staff=True
        )

        self.client.force_authenticate(user=usuario_staff)

        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 403)
    def test_usuario_sin_sesion_no_puede_descargar_documento(self):
        respuesta = self.client.get(self.url)

        self.assertEqual(respuesta.status_code, 401)
    def test_finanzas_no_puede_descargar_documentos(self):
        usuario_finanzas = User.objects.create_user(
            username='finanzas_doc',
            email='finanzas_doc@servihome.test',
            password='ClaveFinanzas123!'
        )

        perfil_finanzas = usuario_finanzas.perfil
        perfil_finanzas.rol = 'finanzas'
        perfil_finanzas.save(update_fields=['rol'])

        documento_finanzas = DocumentoVerificacion.objects.create(
            perfil=perfil_finanzas,
            tipo='identidad',
            archivo=SimpleUploadedFile(
                'documento_finanzas.pdf',
                b'%PDF-1.4 contenido de prueba',
                content_type='application/pdf'
            )
        )

        self.client.force_authenticate(user=usuario_finanzas)

        respuesta = self.client.get(
            f'/api/usuarios/documentos/'
            f'{documento_finanzas.pk}/descargar/'
        )

        self.assertEqual(respuesta.status_code, 403)
class DocumentosClientesTests(TestCase):
    def test_finanzas_no_puede_consultar_documentos(self):
        usuario_finanzas = User.objects.create_user(
            username='finanzas_consulta',
            password='ClaveFinanzas123!'
        )

        perfil = usuario_finanzas.perfil
        perfil.rol = 'finanzas'
        perfil.save(update_fields=['rol'])

        self.api.force_authenticate(user=usuario_finanzas)

        respuesta = self.api.get(self.url_mis_documentos)

        self.assertEqual(respuesta.status_code, 403)

    def test_finanzas_no_puede_subir_documentos(self):
        usuario_finanzas = User.objects.create_user(
            username='finanzas_carga',
            password='ClaveFinanzas123!'
        )

        perfil = usuario_finanzas.perfil
        perfil.rol = 'finanzas'
        perfil.save(update_fields=['rol'])

        self.api.force_authenticate(user=usuario_finanzas)

        respuesta = self.api.post(
            self.url_mis_documentos,
            {
                'tipo': 'identidad',
                'archivo': self.crear_pdf()
            },
            format='multipart'
        )

        self.assertEqual(respuesta.status_code, 403)
    def setUp(self):
        self.api = APIClient()

        self.usuario_cliente = User.objects.create_user(
            username='cliente_documentos',
            email='cliente_documentos@test.com',
            password='ClaveCliente123!'
        )

        self.usuario_otro = User.objects.create_user(
            username='otro_cliente_documentos',
            password='ClaveOtro123!'
        )

        self.usuario_admin = User.objects.create_user(
            username='admin_documentos',
            password='ClaveAdmin123!',
            is_staff=True
        )
        permisos = Permission.objects.filter(
            content_type__app_label='usuarios',
            codename__in=[
                'view_documentoverificacion',
                'change_documentoverificacion'
            ]
        )
        self.usuario_admin.user_permissions.set(permisos)

        self.perfil = self.usuario_cliente.perfil
        self.perfil.rol = 'cliente'
        self.perfil.save(update_fields=['rol'])

        self.url_mis_documentos = (
            '/api/usuarios/mis-documentos/'
        )

        self.url_admin_documentos = (
            '/api/usuarios/admin/documentos/'
        )

    def crear_pdf(self):
        return SimpleUploadedFile(
            'cedula_prueba.pdf',
            b'%PDF-1.4 contenido de prueba',
            content_type='application/pdf'
        )

    def test_cliente_puede_subir_documento_identidad(self):
        self.api.force_authenticate(
            user=self.usuario_cliente
        )

        respuesta = self.api.post(
            self.url_mis_documentos,
            {
                'tipo': 'identidad',
                'archivo': self.crear_pdf()
            },
            format='multipart'
        )

        self.assertEqual(respuesta.status_code, 201)

        documento = DocumentoVerificacion.objects.get(
            perfil=self.perfil,
            tipo='identidad'
        )

        self.assertEqual(documento.estado, 'pendiente')

    def test_cliente_no_puede_subir_documentos_profesionales(self):
        self.api.force_authenticate(
            user=self.usuario_cliente
        )

        for tipo in ['experiencia', 'acreditacion']:
            respuesta = self.api.post(
                self.url_mis_documentos,
                {
                    'tipo': tipo,
                    'archivo': self.crear_pdf()
                },
                format='multipart'
            )

            self.assertEqual(
                respuesta.status_code,
                400
            )
    def test_cliente_solo_puede_ver_sus_documentos(self):
        documento_propio = DocumentoVerificacion.objects.create(
            perfil=self.perfil,
            tipo='identidad',
            archivo=self.crear_pdf()
        )

        documento_ajeno = DocumentoVerificacion.objects.create(
            perfil=self.usuario_otro.perfil,
            tipo='identidad',
            archivo=self.crear_pdf()
        )

        self.api.force_authenticate(
            user=self.usuario_cliente
        )

        respuesta = self.api.get(
            self.url_mis_documentos
        )

        self.assertEqual(respuesta.status_code, 200)

        contenido = respuesta.data

        if isinstance(contenido, dict):
            contenido = contenido.get('results', [])

        ids = [item['id'] for item in contenido]

        self.assertIn(documento_propio.pk, ids)
        self.assertNotIn(documento_ajeno.pk, ids)

    def test_administrador_puede_listar_documentos_de_clientes(self):
        documento = DocumentoVerificacion.objects.create(
            perfil=self.perfil,
            tipo='identidad',
            archivo=self.crear_pdf()
        )

        self.api.force_authenticate(
            user=self.usuario_admin
        )

        respuesta = self.api.get(
            self.url_admin_documentos
        )

        self.assertEqual(respuesta.status_code, 200)

        contenido = respuesta.data

        if isinstance(contenido, dict):
            contenido = contenido.get(
                'results',
                []
            )

        ids = [item['id'] for item in contenido]

        self.assertIn(documento.pk, ids)

    def test_admin_aprueba_identidad_cliente_sin_alterar_otros_estados(self):
        documento = DocumentoVerificacion.objects.create(
            perfil=self.perfil,
            tipo='identidad',
            archivo=self.crear_pdf()
        )

        self.api.force_authenticate(
            user=self.usuario_admin
        )

        respuesta = self.api.patch(
            f'/api/usuarios/admin/documentos/{documento.pk}/',
            {
                'estado': 'aprobado',
                'observacion': 'Documento validado'
            },
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)

        self.perfil.refresh_from_db()
        documento.refresh_from_db()

        self.assertEqual(documento.estado, 'aprobado')
        self.assertEqual(
            self.perfil.estado_identidad,
            'aprobado'
        )
        self.assertEqual(
            self.perfil.estado_verificacion,
            'no_aplica'
        )
        self.assertTrue(self.perfil.disponible)

    def test_admin_rechaza_identidad_cliente(self):
        documento = DocumentoVerificacion.objects.create(
            perfil=self.perfil,
            tipo='identidad',
            archivo=self.crear_pdf()
        )

        self.api.force_authenticate(
            user=self.usuario_admin
        )

        respuesta = self.api.patch(
            f'/api/usuarios/admin/documentos/{documento.pk}/',
            {
                'estado': 'rechazado',
                'observacion': 'Documento ilegible'
            },
            format='json'
        )

        self.assertEqual(respuesta.status_code, 200)

        self.perfil.refresh_from_db()
        documento.refresh_from_db()

        self.assertEqual(documento.estado, 'rechazado')
        self.assertEqual(
            self.perfil.estado_identidad,
            'rechazado'
        )
        self.assertEqual(
            self.perfil.estado_verificacion,
            'no_aplica'
        )
        self.assertTrue(self.perfil.disponible)
