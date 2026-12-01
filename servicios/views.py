from django.db import transaction
from drf_spectacular.utils import extend_schema, OpenApiResponse
from rest_framework import generics, status, serializers
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.response import Response
from django.contrib.auth import get_user_model
from rest_framework.permissions import (
    AllowAny,
    IsAuthenticated,
    IsAdminUser,
    BasePermission,
)
from drf_spectacular.utils import (
    extend_schema,
    OpenApiResponse,
    OpenApiParameter,
    OpenApiTypes,
    inline_serializer,
)
from django.db.models import Q
from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404
from rest_framework.parsers import MultiPartParser, FormParser
from django.db.models import Avg, Count, Sum
from datetime import timedelta
from django.http import HttpResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from decimal import Decimal
from django.db.models.functions import (
    TruncDate,
    TruncWeek,
    TruncMonth,
    TruncYear,
)
from .notificaciones import enviar_correo
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from usuarios.models import Perfil
import secrets
from .models import (
    Categoria,
    Servicio,
    SolicitudServicio,
    ServicioProfesional,
    PropuestaPrecio,
    TrabajoPortafolio,
    Resena,
    Pago,
    Incidente,
    ConsentimientoCookies,
)

from mercadopago.webhook import (
    WebhookSignatureValidator,
    InvalidWebhookSignatureError,
)

from .serializers import (
    CategoriaSerializer,
    ServicioSerializer,
    SolicitudServicioSerializer,
    OfertaPublicaSerializer,
    PropuestaPrecioSerializer,
    ServicioProfesionalSerializer,
    TrabajoPortafolioSerializer,
    ResenaSerializer,
    PagoSerializer,
    IncidenteSerializer,
    IncidenteAdminSerializer,
    ConsentimientoCookiesSerializer,
    EstadisticasGeneralesSerializer,
    FinanzasResumenSerializer,
)
import mercadopago
import uuid
from django.conf import settings
import logging

logger = logging.getLogger(__name__)


CAMPOS_SENSIBLES_MP = {
    'access_token',
    'authorization',
    'token',
    'secret',
    'password',
    'email',
    'phone',
    'payer',
    'card',
    'identification',
    'address',
}


def sanitizar_respuesta_mp(valor):
    if isinstance(valor, dict):
        resultado = {}

        for clave, contenido in valor.items():
            clave_normalizada = str(clave).lower()

            if clave_normalizada in CAMPOS_SENSIBLES_MP:
                resultado[clave] = '[REDACTADO]'
            else:
                resultado[clave] = sanitizar_respuesta_mp(contenido)

        return resultado

    if isinstance(valor, list):
        return [
            sanitizar_respuesta_mp(elemento)
            for elemento in valor
        ]

    if isinstance(valor, str):
        return valor[:2000]

    return valor

def exigir_profesional_aprobado(perfil):
    if (
        perfil.rol == 'profesional'
        and perfil.estado_verificacion != 'aprobado'
    ):
        raise PermissionDenied(
            'Debes estar aprobado por ServiHome para utilizar '
            'las funcionalidades profesionales.'
        )
class OfertaPublicaListAPIView(generics.ListAPIView):
    """Ofertas aprobadas de profesionales aprobados y disponibles."""

    serializer_class = OfertaPublicaSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):

        return (
            ServicioProfesional.objects
            .filter(
                    estado_aprobacion='aprobado',
                    profesional__estado_identidad='aprobado',
                    profesional__estado_verificacion='aprobado',
                    profesional__disponible=True,
                    servicio__activo=True,
)
            .select_related(
                'profesional__usuario',
                'servicio__categoria',
            )
            .order_by('id')
        )



class CategoriaListAPIView(generics.ListAPIView):
    queryset = Categoria.objects.filter(activa=True)
    serializer_class = CategoriaSerializer
    permission_classes = [AllowAny]


class ServicioListAPIView(generics.ListAPIView):
    serializer_class = ServicioSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        queryset = (
            Servicio.objects
            .filter(activo=True)
            .select_related('categoria')
        )

        termino = self.request.query_params.get('search', '').strip()

        if termino:
            queryset = queryset.filter(
                Q(nombre__icontains=termino)
                | Q(descripcion__icontains=termino)
                | Q(categoria__nombre__icontains=termino)
            )

        return queryset


class SolicitudListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = SolicitudServicioSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):

        usuario = self.request.user

        try:
            perfil = Perfil.objects.get(usuario=usuario)
        except Perfil.DoesNotExist:
            return SolicitudServicio.objects.none()

        exigir_profesional_aprobado(perfil)
        if perfil.rol == 'cliente':
            filtro = {'cliente': perfil}
        elif perfil.rol == 'profesional':
            filtro = {'profesional': perfil}
        else:
            return SolicitudServicio.objects.none()

        return (
            SolicitudServicio.objects
            .filter(**filtro)
            .select_related(
                'cliente__usuario',
                'profesional__usuario',
                'servicio',
            )
        )

    def create(self, request, *args, **kwargs):
        try:
            perfil = Perfil.objects.get(usuario=request.user)
        except Perfil.DoesNotExist:
            raise PermissionDenied(
                'Tu usuario no tiene un perfil configurado.'
            )

        if perfil.rol != 'cliente':
            raise PermissionDenied(
                'Solo los clientes pueden crear solicitudes.'
            )

        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        perfil = Perfil.objects.get(usuario=self.request.user)

        aceptar_precio = serializer.validated_data.pop(
            'aceptar_precio_publicado',
            False
        )

        precio_acordado = None

        if aceptar_precio:
            profesional = serializer.validated_data['profesional']
            servicio = serializer.validated_data['servicio']

            oferta = ServicioProfesional.objects.get(
                profesional=profesional,
                servicio=servicio,
                estado_aprobacion='aprobado'
            )

            precio_acordado = oferta.precio

        serializer.save(
            cliente=perfil,
            estado='pendiente',
            precio_acordado=precio_acordado,
        )

@extend_schema(
    tags=['Solicitudes'],
    summary='Actualizar estado de una solicitud',
    description=(
        'Permite al profesional aceptar, rechazar, iniciar o completar '
        'una solicitud. El cliente puede cancelar solicitudes pendientes '
        'o aceptadas.'
    ),
    request={
        'application/json': {
            'type': 'object',
            'properties': {
                'estado': {
                    'type': 'string',
                    'enum': [
                        'aceptada',
                        'rechazada',
                        'en_proceso',
                        'completada',
                        'cancelada',
                    ],
                }
            },
            'required': ['estado'],
        }
    },
    responses={
        200: OpenApiResponse(description='Estado actualizado correctamente.'),
        400: OpenApiResponse(description='Cambio de estado no permitido.'),
        403: OpenApiResponse(description='No tienes permiso para modificar esta solicitud.'),
        404: OpenApiResponse(description='La solicitud no existe.'),
    },
)
class SolicitudDetailAPIView(generics.RetrieveAPIView):

    serializer_class = SolicitudServicioSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        try:
            perfil = Perfil.objects.get(usuario=self.request.user)
        except Perfil.DoesNotExist:
            return SolicitudServicio.objects.none()
        exigir_profesional_aprobado(perfil)
        if perfil.rol == 'cliente':
            filtro = {'cliente': perfil}
        elif perfil.rol == 'profesional':
            filtro = {'profesional': perfil}
        else:
            return SolicitudServicio.objects.none()

        return (
            SolicitudServicio.objects
            .filter(**filtro)
            .select_related(
                'cliente__usuario',
                'profesional__usuario',
                'servicio',
            )
        )
class SolicitudEstadoAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary='Actualizar estado de una solicitud',
        request=inline_serializer(
            name='SolicitudEstadoRequest',
            fields={
                'estado': serializers.ChoiceField(
                    choices=['rechazada', 'aceptada', 'en_proceso',
                             'completada', 'cancelada']
                ),
                'codigo': serializers.CharField(required=False),
            },
        ),
        responses={
            200: inline_serializer(
                name='SolicitudEstadoResponse',
                fields={
                    'mensaje': serializers.CharField(),
                    'solicitud_id': serializers.IntegerField(),
                    'estado': serializers.CharField(),
                },
            ),
        },
    )
    def patch(self, request, pk):
        try:
            perfil = Perfil.objects.get(usuario=request.user)
        except Perfil.DoesNotExist:
            raise PermissionDenied(
                'Tu usuario no tiene un perfil configurado.'
            )
        exigir_profesional_aprobado(perfil)
        with transaction.atomic():
            try:
                solicitud = (
                    SolicitudServicio.objects
                    .select_for_update()
                    .get(pk=pk)
                )
            except SolicitudServicio.DoesNotExist:
                return Response(
                    {'error': 'La solicitud no existe.'},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if perfil.rol == 'profesional':
                if solicitud.profesional_id != perfil.id:
                    raise PermissionDenied(
                        'Esta solicitud no te corresponde.'
                    )

                estados_permitidos = {
                    'pendiente': ['rechazada', 'aceptada'],
                    'aceptada': ['en_proceso'],
                    'en_proceso': ['completada'],
                }


            elif perfil.rol == 'cliente':
                if solicitud.cliente_id != perfil.id:
                    raise PermissionDenied(
                        'Esta solicitud no te corresponde.'
                    )

                estados_permitidos = {
                    'pendiente': ['cancelada'],
                    'aceptada': ['cancelada'],
                }

            else:
                raise PermissionDenied(
                    'Tu rol no puede cambiar solicitudes.'
                )

            nuevo_estado = request.data.get('estado')
            permitidos = estados_permitidos.get(
                solicitud.estado, []
            )

            if nuevo_estado not in permitidos:
                return Response(
                    {'error': 'No puedes realizar ese cambio de estado.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if (
                perfil.rol == 'profesional'
                and solicitud.estado == 'pendiente'
                and nuevo_estado == 'aceptada'
            ):
                if solicitud.precio_acordado is None:
                    return Response(
                        {
                            'error': (
                                'El cliente debe aceptar primero '
                                'un precio para poder aceptar la solicitud.'
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                solicitud.codigo_inicio = (
                    f"{secrets.randbelow(1000000):06d}"
                )
                solicitud.estado = 'aceptada'
                solicitud.save(
                    update_fields=[
                        'estado',
                        'codigo_inicio',
                    ]
                )

                destinatario = solicitud.cliente.usuario

                asunto = 'Solicitud aceptada - ServiHome'

                mensaje_correo = (
                    f'Hola {destinatario.username},\n\n'
                    'El profesional ha aceptado tu solicitud '
                    'y el precio acordado.\n\n'
                    f'Servicio: {solicitud.servicio.nombre}\n'
                    f'Profesional: '
                    f'{solicitud.profesional.usuario.username}\n'
                    f'Precio acordado: ${solicitud.precio_acordado}\n\n'
                    'Puedes consultar el código de inicio '
                    'en ServiHome.\n\n'
                    'Equipo ServiHome'
                )

                transaction.on_commit(
                    lambda: enviar_correo(
                        destinatario=destinatario.email,
                        asunto=asunto,
                        mensaje=mensaje_correo,
                    )
                )

            if nuevo_estado in ['en_proceso', 'completada']:
                if perfil.rol != 'profesional':
                    raise PermissionDenied(
                        'Solo el profesional puede validar estos códigos.'
                    )

                codigo = str(
                    request.data.get('codigo', '')
                ).strip()

                if nuevo_estado == 'en_proceso':
                    codigo_esperado = solicitud.codigo_inicio
                    mensaje_error = 'El código de inicio es incorrecto.'
                else:
                    codigo_esperado = solicitud.codigo_finalizacion
                    mensaje_error = (
                        'El código de finalización es incorrecto.'
                    )

                if (
                    not codigo_esperado
                    or len(codigo) != 6
                    or not codigo.isdigit()
                    or not secrets.compare_digest(
                        codigo,
                        codigo_esperado
                    )
                ):
                    return Response(
                        {'error': mensaje_error},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                if nuevo_estado == 'en_proceso':
                    solicitud.codigo_finalizacion = (
                        f"{secrets.randbelow(1000000):06d}"
                    )

                    solicitud.estado = 'en_proceso'
                    solicitud.save(
                        update_fields=[
                            'estado',
                            'codigo_finalizacion',
                        ]
                    )

                    destinatario = solicitud.cliente.usuario

                    asunto = 'Servicio iniciado - ServiHome'

                    mensaje_correo = (
                        f'Hola {destinatario.username},\n\n'
                        'El profesional ha iniciado tu servicio.\n\n'
                        f'Servicio: {solicitud.servicio.nombre}\n'
                        f'Profesional: '
                        f'{solicitud.profesional.usuario.username}\n\n'
                        'Puedes consultar el estado de tu solicitud '
                        'en ServiHome.\n\n'
                        'Equipo ServiHome'
                    )

                    transaction.on_commit(
                        lambda: enviar_correo(
                            destinatario=destinatario.email,
                            asunto=asunto,
                            mensaje=mensaje_correo,
                        )
                    )

                else:
                    solicitud.estado = 'completada'
                    solicitud.save(update_fields=['estado'])

                    destinatario = solicitud.cliente.usuario

                    asunto = 'Servicio completado - ServiHome'

                    mensaje_correo = (
                        f'Hola {destinatario.username},\n\n'
                        'Tu servicio ha sido marcado como completado.\n\n'
                        f'Servicio: {solicitud.servicio.nombre}\n'
                        f'Profesional: '
                        f'{solicitud.profesional.usuario.username}\n'
                        f'Precio acordado: ${solicitud.precio_acordado}\n\n'
                        'Gracias por utilizar ServiHome. '
                        'Puedes ingresar para consultar el servicio '
                        'y dejar tu reseña.\n\n'
                        'Equipo ServiHome'
                    )

                    transaction.on_commit(
                        lambda: enviar_correo(
                            destinatario=destinatario.email,
                            asunto=asunto,
                            mensaje=mensaje_correo,
                        )
                    )

            else:
                solicitud.estado = nuevo_estado
                solicitud.save(update_fields=['estado'])

        return Response({
            'mensaje': 'Estado actualizado correctamente.',
            'solicitud_id': solicitud.id,
            'estado': solicitud.estado,
        })



# =========================================================
# ADMINISTRACIÓN DE OFERTAS PROFESIONALES
# =========================================================
@extend_schema(
    tags=['Administración de ofertas'],
    summary='Listar ofertas pendientes',
    description='Lista las ofertas profesionales que esperan aprobación administrativa.',
    responses={
        200: OpenApiResponse(
            description='Lista de ofertas pendientes con información del profesional y servicio.'
        ),
        403: OpenApiResponse(description='No tienes permisos de administrador.'),
    },
)
class OfertaPendienteListAPIView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        """Lista las ofertas que esperan aprobación."""

        ofertas = (
            ServicioProfesional.objects
            .filter(estado_aprobacion='pendiente')
            .select_related(
                'profesional__usuario',
                'servicio',
                'servicio__categoria',
            )
            .order_by('id')
        )

        resultados = []

        for oferta in ofertas:
            resultados.append({
                'id': oferta.id,
                'profesional_id': oferta.profesional_id,
                'profesional': oferta.profesional.usuario.username,
                'estado_identidad': (
                oferta.profesional.estado_identidad
                ),
                'servicio_id': oferta.servicio_id,
                'servicio': oferta.servicio.nombre,
                'categoria': oferta.servicio.categoria.nombre,
                'precio': oferta.precio,
                'estado_aprobacion': oferta.estado_aprobacion,
            })

        return Response(resultados)

@extend_schema(
    tags=['Administración de ofertas'],
    summary='Aprobar o rechazar una oferta',
    description=(
        'Permite al administrador aprobar o rechazar una oferta. '
        'Para aprobarla, el profesional debe estar previamente aprobado.'
    ),
    request={
        'application/json': {
            'type': 'object',
            'properties': {
                'estado_aprobacion': {
                    'type': 'string',
                    'enum': ['aprobado', 'rechazado'],
                }
            },
            'required': ['estado_aprobacion'],
        }
    },
    responses={
        200: OpenApiResponse(description='Estado de la oferta actualizado.'),
        400: OpenApiResponse(description='Estado inválido o la oferta ya fue revisada.'),
        403: OpenApiResponse(description='No tienes permisos de administrador.'),
        404: OpenApiResponse(description='La oferta no existe.'),
    },
)
class OfertaEstadoAPIView(APIView):
    permission_classes = [IsAdminUser]

    def patch(self, request, pk):
        """Aprueba o rechaza una oferta profesional."""

        nuevo_estado = request.data.get('estado_aprobacion')

        if nuevo_estado not in ['aprobado', 'rechazado']:
            return Response(
                {
                    'error': (
                        'El estado debe ser aprobado o rechazado.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            try:
                oferta = (
                    ServicioProfesional.objects
                    .select_for_update()
                    .select_related('profesional')
                    .get(pk=pk)
                )
            except ServicioProfesional.DoesNotExist:
                return Response(
                    {'error': 'La oferta no existe.'},
                    status=status.HTTP_404_NOT_FOUND
                )

            if oferta.estado_aprobacion != 'pendiente':
                return Response(
                    {'error': 'Esta oferta ya fue revisada.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if nuevo_estado == 'aprobado':
                if (
                    oferta.profesional.estado_identidad != 'aprobado'
                or oferta.profesional.estado_verificacion != 'aprobado'
                    ):
                    return Response(
            {
                'error': (
                    'No puedes aprobar una oferta de un profesional '
                    'que no tenga su identidad y verificación aprobadas.'
                )
            },
            status=status.HTTP_400_BAD_REQUEST
        )

            oferta.estado_aprobacion = nuevo_estado
            oferta.save(update_fields=['estado_aprobacion'])

        return Response({
            'mensaje': 'Estado de la oferta actualizado.',
            'oferta_id': oferta.id,
            'estado_aprobacion': oferta.estado_aprobacion,
        })
class PropuestaPrecioListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get_solicitud_y_perfil(self, request, pk):
        try:
            perfil = Perfil.objects.get(usuario=request.user)
        except Perfil.DoesNotExist:
            raise PermissionDenied(
                'Tu usuario no tiene un perfil configurado.'
            )
        exigir_profesional_aprobado(perfil)
        try:
            solicitud = (
                SolicitudServicio.objects
                .select_for_update()
                .get(pk=pk)
            )
        except SolicitudServicio.DoesNotExist:
            return None, perfil

        if perfil.id not in [
            solicitud.cliente_id,
            solicitud.profesional_id,
        ]:
            raise PermissionDenied(
                'No participas en esta solicitud.'
            )

        return solicitud, perfil

    @extend_schema(
        summary='Listar propuestas de precio de una solicitud',
        responses={200: PropuestaPrecioSerializer(many=True)},
    )
    def get(self, request, pk):
        with transaction.atomic():
            solicitud, perfil = self.get_solicitud_y_perfil(
                request, pk
            )

            if solicitud is None:
                return Response(
                    {'error': 'La solicitud no existe.'},
                    status=status.HTTP_404_NOT_FOUND,
                )

            propuestas = solicitud.propuestas.select_related(
                'proponente__usuario'
            ).order_by('fecha_creacion')

            serializer = PropuestaPrecioSerializer(
                propuestas,
                many=True
            )

            return Response(serializer.data)
    @extend_schema(
        summary='Enviar una propuesta de precio',
        request=PropuestaPrecioSerializer,
        responses={
            201: inline_serializer(
                name='PropuestaPrecioCreateResponse',
                fields={
                    'mensaje': serializers.CharField(),
                    'propuesta': PropuestaPrecioSerializer(),
                },
            ),
        },
    )
    def post(self, request, pk):
        serializer = PropuestaPrecioSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        precio = serializer.validated_data['precio']

        with transaction.atomic():
            solicitud, perfil = self.get_solicitud_y_perfil(
                request, pk
            )

            if solicitud is None:
                return Response(
                    {'error': 'La solicitud no existe.'},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if solicitud.estado != 'pendiente':
                return Response(
                    {
                        'error': (
                            'Esta solicitud ya no está en negociación.'
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            propuesta_pendiente = solicitud.propuestas.filter(
                estado='pendiente'
            ).first()

            if propuesta_pendiente:
                if propuesta_pendiente.proponente_id == perfil.id:
                    return Response(
                        {
                            'error': (
                                'Debes esperar a que la otra persona '
                                'responda tu propuesta.'
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                propuesta_pendiente.estado = 'reemplazada'
                propuesta_pendiente.save(
                    update_fields=['estado']
                )

            propuesta = PropuestaPrecio.objects.create(
                solicitud=solicitud,
                proponente=perfil,
                precio=precio,
            )
            if perfil.id == solicitud.cliente_id:
                destinatario = solicitud.profesional.usuario
            else:
                destinatario = solicitud.cliente.usuario

            asunto = 'Nueva propuesta de precio - ServiHome'

            mensaje = (
                f'Hola {destinatario.username},\n\n'
                'Has recibido una nueva propuesta de precio.\n\n'
                f'Servicio: {solicitud.servicio.nombre}\n'
                f'Precio propuesto: ${propuesta.precio}\n'
                f'Propuesto por: {perfil.usuario.username}\n\n'
                'Ingresa a ServiHome para revisar la propuesta.\n\n'
                'Equipo ServiHome'
            )

            transaction.on_commit(
                lambda: enviar_correo(
                    destinatario=destinatario.email,
                    asunto=asunto,
                    mensaje=mensaje,
                )
            )

        respuesta = PropuestaPrecioSerializer(propuesta)

        return Response(
            {
                'mensaje': 'Propuesta enviada correctamente.',
                'propuesta': respuesta.data,
            },
            status=status.HTTP_201_CREATED,
        )


class PropuestaPrecioRespuestaAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary='Aceptar o rechazar una propuesta de precio',
        request=inline_serializer(
            name='PropuestaPrecioRespuestaRequest',
            fields={
                'accion': serializers.ChoiceField(
                    choices=['aceptar', 'rechazar']
                ),
            },
        ),
        responses={
            200: inline_serializer(
                name='PropuestaPrecioRespuestaResponse',
                fields={
                    'mensaje': serializers.CharField(),
                    'propuesta': PropuestaPrecioSerializer(),
                },
            ),
        },
    )
    def patch(self, request, pk, propuesta_id):
        accion = request.data.get('accion')

        if accion not in ['aceptar', 'rechazar']:
            return Response(
                {'error': 'La acción debe ser aceptar o rechazar.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            try:
                perfil = Perfil.objects.get(usuario=request.user)
            except Perfil.DoesNotExist:
                raise PermissionDenied(
                    'Tu usuario no tiene un perfil configurado.'
                )
            exigir_profesional_aprobado(perfil)
            try:
                solicitud = (
                    SolicitudServicio.objects
                    .select_for_update()
                    .get(pk=pk)
                )
            except SolicitudServicio.DoesNotExist:
                return Response(
                    {'error': 'La solicitud no existe.'},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if perfil.id not in [
                solicitud.cliente_id,
                solicitud.profesional_id,
            ]:
                raise PermissionDenied(
                    'No participas en esta solicitud.'
                )

            try:
                propuesta = solicitud.propuestas.select_for_update().get(
                    pk=propuesta_id
                )
            except PropuestaPrecio.DoesNotExist:
                return Response(
                    {'error': 'La propuesta no existe.'},
                    status=status.HTTP_404_NOT_FOUND,
                )

            if propuesta.estado != 'pendiente':
                return Response(
                    {'error': 'Esta propuesta ya fue respondida.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if propuesta.proponente_id == perfil.id:
                return Response(
                    {
                        'error': (
                            'No puedes responder tu propia propuesta.'
                        )
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )

            if solicitud.estado != 'pendiente':
                return Response(
                    {
                        'error': (
                            'La solicitud ya no está en negociación.'
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if accion == 'aceptar':
                propuesta.estado = 'aceptada'
                propuesta.save(update_fields=['estado'])

                solicitud.codigo_inicio = (
                    f"{secrets.randbelow(1000000):06d}"
                )

                solicitud.propuestas.filter(
                    estado='pendiente'
                ).exclude(
                    pk=propuesta.id
                ).update(
                    estado='reemplazada'
                )

                solicitud.precio_acordado = propuesta.precio
                solicitud.estado = 'aceptada'
                solicitud.save(
                update_fields=[
                    'precio_acordado',
                    'estado',
                    'codigo_inicio',
                ]
                )

                mensaje = (
                    'Propuesta aceptada. El precio quedó acordado.'
                )

            else:
                propuesta.estado = 'rechazada'
                propuesta.save(update_fields=['estado'])

                mensaje = 'Propuesta rechazada.'

            destinatario = propuesta.proponente.usuario

            asunto = (
                'Propuesta aceptada - ServiHome'
                if accion == 'aceptar'
                else 'Propuesta rechazada - ServiHome'
            )

            if accion == 'aceptar':
                detalle = (
                    'Tu propuesta fue aceptada. '
                    'El precio quedó acordado.'
                )
            else:
                detalle = (
                    'Tu propuesta fue rechazada. '
                    'Puedes revisar la solicitud en ServiHome.'
                )

            mensaje_correo = (
                f'Hola {destinatario.username},\n\n'
                f'{detalle}\n\n'
                f'Servicio: {solicitud.servicio.nombre}\n'
                f'Precio propuesto: ${propuesta.precio}\n\n'
                'Ingresa a ServiHome para consultar los detalles.\n\n'
                'Equipo ServiHome'
            )

            transaction.on_commit(
                lambda: enviar_correo(
                    destinatario=destinatario.email,
                    asunto=asunto,
                    mensaje=mensaje_correo,
                )
            )

        return Response({
            'mensaje': mensaje,
            'propuesta': PropuestaPrecioSerializer(propuesta).data,
        })

class ServicioProfesionalListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = ServicioProfesionalSerializer
    permission_classes = [IsAuthenticated]

    def get_perfil(self):
        try:
            perfil = Perfil.objects.get(usuario=self.request.user)
        except Perfil.DoesNotExist:
            raise PermissionDenied(
                'Tu usuario no tiene un perfil configurado.'
            )

        if perfil.rol != 'profesional':
            raise PermissionDenied(
                'Solo los profesionales pueden gestionar ofertas.'
            )
        exigir_profesional_aprobado(perfil)
        return perfil

    def get_queryset(self):
        perfil = self.get_perfil()

        return ServicioProfesional.objects.filter(
            profesional=perfil
        ).select_related('servicio')

    def perform_create(self, serializer):
        perfil = self.get_perfil()

        if perfil.estado_identidad != 'aprobado':
            raise PermissionDenied(
            'Debes tener tu identidad aprobada para ofrecer servicios.'
        )
        if perfil.estado_verificacion != 'aprobado':
            raise PermissionDenied(
        'Debes estar aprobado por ServiHome para ofrecer servicios.'
    )

        serializer.save(
            profesional=perfil,
            estado_aprobacion='pendiente'
    )


class ServicioProfesionalDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ServicioProfesionalSerializer
    permission_classes = [IsAuthenticated]

    def get_perfil(self):
        try:
            perfil = Perfil.objects.get(usuario=self.request.user)
        except Perfil.DoesNotExist:
            raise PermissionDenied(
                'Tu usuario no tiene un perfil configurado.'
            )

        if perfil.rol != 'profesional':
            raise PermissionDenied(
                'Solo los profesionales pueden gestionar ofertas.'
            )
        exigir_profesional_aprobado(perfil)
        return perfil

    def get_queryset(self):
        perfil = self.get_perfil()

        return ServicioProfesional.objects.filter(
            profesional=perfil
        ).select_related('servicio')

    def perform_update(self, serializer):
        perfil = self.get_perfil()

        if perfil.estado_identidad != 'aprobado':
            raise PermissionDenied(
                'Debes tener tu identidad aprobada para modificar tus ofertas.'
            )

        if perfil.estado_verificacion != 'aprobado':
            raise PermissionDenied(
                'Debes estar aprobado por ServiHome para ofrecer servicios.'
            )

        serializer.save(
            estado_aprobacion='pendiente'
        )

    def perform_destroy(self, instance):
        existe_solicitud = SolicitudServicio.objects.filter(
            profesional=instance.profesional,
            servicio=instance.servicio
        ).exists()

        if existe_solicitud:
            raise ValidationError(
                'No puedes eliminar esta oferta porque tiene '
                'solicitudes asociadas.'
            )

        instance.delete()

class MiPortafolioListCreateAPIView(generics.ListCreateAPIView):

    serializer_class = TrabajoPortafolioSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    def get_perfil(self):
        try:
            perfil = Perfil.objects.get(usuario=self.request.user)
        except Perfil.DoesNotExist:
            raise PermissionDenied(
                'Tu usuario no tiene un perfil configurado.'
            )

        if perfil.rol != 'profesional':
            raise PermissionDenied(
                'Solo los profesionales pueden gestionar su portafolio.'
            )
        exigir_profesional_aprobado(perfil)
        return perfil

    def get_queryset(self):
        perfil = self.get_perfil()

        return TrabajoPortafolio.objects.filter(
            profesional=perfil
        ).select_related('servicio')

    def perform_create(self, serializer):
        perfil = self.get_perfil()

        serializer.save(
            profesional=perfil
        )


class MiPortafolioDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = TrabajoPortafolioSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get_queryset(self):
        try:
            perfil = Perfil.objects.get(usuario=self.request.user)
        except Perfil.DoesNotExist:
            raise PermissionDenied(
                'Tu usuario no tiene un perfil configurado.'
            )

        if perfil.rol != 'profesional':
            raise PermissionDenied(
                'Solo los profesionales pueden gestionar su portafolio.'
            )
        exigir_profesional_aprobado(perfil)

        return TrabajoPortafolio.objects.filter(
            profesional=perfil
        )
class PortafolioProfesionalListAPIView(generics.ListAPIView):
    serializer_class = TrabajoPortafolioSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):
        profesional_id = self.kwargs['profesional_id']

        return (
            TrabajoPortafolio.objects
            .filter(
                    profesional_id=profesional_id,
                    profesional__rol='profesional',
                    profesional__estado_identidad='aprobado',
                    profesional__estado_verificacion='aprobado',
                    activo=True,
)
            .select_related('profesional__usuario', 'servicio')
            .order_by('-fecha_publicacion')
        )
# RESEÑAS Y CALIFICACIONES


class ResenaCreateAPIView(generics.CreateAPIView):

    serializer_class = ResenaSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):

        perfil = get_object_or_404(
            Perfil,
            usuario=self.request.user
        )

        if perfil.rol != 'cliente':
            raise PermissionDenied(
                'Solo los clientes pueden crear reseñas.'
            )

        solicitud = get_object_or_404(
            SolicitudServicio,
            pk=self.kwargs['pk']
        )

        if solicitud.cliente_id != perfil.id:
            raise PermissionDenied(
                'Esta solicitud no te pertenece.'
            )

        if solicitud.estado != 'completada':
            raise ValidationError(
                'Solo puedes reseñar servicios completados.'
            )

        if Resena.objects.filter(solicitud=solicitud).exists():
            raise ValidationError(
                'Esta solicitud ya tiene una reseña.'
            )

        serializer.save(solicitud=solicitud)


class ResenasProfesionalListAPIView(generics.ListAPIView):

    serializer_class = ResenaSerializer
    permission_classes = [AllowAny]

    def get_queryset(self):

        profesional = get_object_or_404(
            Perfil,
            pk=self.kwargs['profesional_id'],
            rol='profesional'
        )

        return (
            Resena.objects
            .filter(
                solicitud__profesional=profesional,
                solicitud__estado='completada'
            )
            .select_related(
                'solicitud__cliente__usuario',
                'solicitud__profesional__usuario'
            )
            .order_by('-fecha_creacion')
        )


class ReputacionProfesionalAPIView(APIView):

    permission_classes = [AllowAny]

    @extend_schema(
        summary='Consultar reputación de un profesional',
        responses={
            200: inline_serializer(
                name='ReputacionProfesionalResponse',
                fields={
                    'profesional_id': serializers.IntegerField(),
                    'promedio_calificacion': serializers.FloatField(),
                    'total_resenas': serializers.IntegerField(),
                },
            ),
        },
    )
    def get(self, request, profesional_id):

        profesional = get_object_or_404(
            Perfil,
            pk=profesional_id,
            rol='profesional'
        )

        resultado = Resena.objects.filter(
            solicitud__profesional=profesional,
            solicitud__estado='completada'
        ).aggregate(
            promedio=Avg('calificacion'),
            total=Count('id')
        )

        promedio = resultado['promedio']

        return Response({
            'profesional_id': profesional.id,
            'promedio_calificacion': (
                round(float(promedio), 2)
                if promedio is not None else 0
            ),
            'total_resenas': resultado['total']
        })
# PAGOS


class PagoCreateAPIView(generics.CreateAPIView):

    serializer_class = PagoSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):

        perfil = get_object_or_404(
            Perfil,
            usuario=self.request.user
        )

        if perfil.rol != 'cliente':
            raise PermissionDenied(
                'Solo los clientes pueden registrar pagos.'
            )

        solicitud = get_object_or_404(
            SolicitudServicio,
            pk=self.kwargs['pk']
        )

        if solicitud.cliente_id != perfil.id:
            raise PermissionDenied(
                'Esta solicitud no te pertenece.'
            )

        if solicitud.estado != 'completada':
            raise ValidationError(
                'Solo puedes registrar pagos de servicios completados.'
            )

        if solicitud.precio_acordado is None:
            raise ValidationError(
                'La solicitud no tiene un precio acordado.'
            )

        if Pago.objects.filter(solicitud=solicitud).exists():
            raise ValidationError(
                'Esta solicitud ya tiene un registro de pago.'
            )

        serializer.save(
            solicitud=solicitud,
            monto_total=solicitud.precio_acordado
        )

class PagoMercadoPagoCreateAPIView(APIView):

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary='Crear una orden de pago en Mercado Pago',
        request=None,
        responses={
            201: inline_serializer(
                name='PagoMercadoPagoCreateResponse',
                fields={
                    'pago_id': serializers.IntegerField(),
                    'order_id': serializers.CharField(required=False),
                    'checkout_url': serializers.URLField(),
                },
            ),
            502: OpenApiResponse(
                description='Error al crear o consultar la orden de pago.',
            ),
            503: OpenApiResponse(
                description='La pasarela de pagos no está configurada.',
            ),
        },
    )
    def post(self, request, pk):

        perfil = get_object_or_404(
            Perfil,
            usuario=request.user
        )

        if perfil.rol != 'cliente':
            raise PermissionDenied(
                'Solo los clientes pueden iniciar pagos.'
            )

        if not settings.MERCADOPAGO_ACCESS_TOKEN:
            return Response(
                {'error': 'La pasarela de pagos no está configurada.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        with transaction.atomic():

            solicitud = get_object_or_404(
                SolicitudServicio.objects.select_for_update(),
                pk=pk
            )

            if solicitud.cliente_id != perfil.id:
                raise PermissionDenied(
                    'Esta solicitud no te pertenece.'
                )

            if solicitud.estado != 'completada':
                raise ValidationError(
                    'El servicio debe estar completado.'
                )

            if not solicitud.precio_acordado:
                raise ValidationError(
                    'La solicitud no tiene un precio acordado.'
                )

            pago = Pago.objects.filter(
                solicitud=solicitud
            ).first()

            if pago:

                if pago.metodo != 'pasarela':
                    raise ValidationError(
                        'Esta solicitud ya tiene otro método de pago.'
                    )

                if pago.estado != 'pendiente':
                    raise ValidationError(
                        'Este pago ya no está pendiente.'
                    )

                if pago.mercadopago_checkout_url:
                    return Response({
                        'checkout_url': pago.mercadopago_checkout_url,
                        'pago_id': pago.id
                    })

                if not pago.mercadopago_idempotency_key:
                    pago.mercadopago_idempotency_key = uuid.uuid4()
                    pago.save(
                        update_fields=['mercadopago_idempotency_key']
                    )

            else:

                pago = Pago.objects.create(
                    solicitud=solicitud,
                    monto_total=solicitud.precio_acordado,
                    metodo='pasarela',
                    estado='pendiente',
                    mercadopago_idempotency_key=uuid.uuid4()
                )

        try:

            sdk = mercadopago.SDK(
                settings.MERCADOPAGO_ACCESS_TOKEN
            )

            request_options = mercadopago.config.RequestOptions(
                custom_headers={
                    'x-idempotency-key': str(
                        pago.mercadopago_idempotency_key
                    )
                }
            )

            monto = str(int(pago.monto_total))

            order_data = {
                'type': 'online',
                'processing_mode': 'manual',
                'total_amount': monto,
                'external_reference': f'servihome_pago_{pago.pk}',
                'description': solicitud.servicio.nombre,
                'payer': {
                    'email': solicitud.cliente.usuario.email
                },
                'items': [{
                    'title': solicitud.servicio.nombre,
                    'quantity': 1,
                    'unit_price': monto
                }],
                'config': {
                    'online': {
                        'success_url': (
                            f'{settings.FRONTEND_URL}/pago/exitoso?pago_id={pago.id}'
                        ),
                        'pending_url': (
                            f'{settings.FRONTEND_URL}/pago/pendiente?pago_id={pago.id}'
                        ),
                        'failure_url': (
                            f'{settings.FRONTEND_URL}/pago/fallido?pago_id={pago.id}'
                        ),
                        'auto_return': 'approved'
                    }
                }
            }

            respuesta = sdk.order().create(
                order_data,
                request_options
            )

            if not respuesta.is_success:

                detalle = respuesta.get('response', {}) 

                detalle_seguro = sanitizar_respuesta_mp(detalle)
                causas_seguras = sanitizar_respuesta_mp(
                    respuesta.error_causes
                )

                logger.warning(
                    'Mercado Pago rechazó la orden. '
                    'pago_id=%s status=%s request_id=%s '
                    'error_message=%s error_causes=%s response=%s',
                    pago.id,
                    respuesta.status_code,
                    respuesta.request_id,
                    respuesta.error_message,
                    causas_seguras,
                    detalle_seguro
                )

                return Response(
                    {
                        'error': 'No fue posible crear la orden de pago.',
                        'codigo': respuesta.status_code
                    },
                    status=status.HTTP_502_BAD_GATEWAY
                )

            datos = respuesta.get('response', {})

            order_id = datos.get('id')
            checkout_url = datos.get('checkout_url')

            if not order_id or not checkout_url:
                return Response(
                    {'error': 'Mercado Pago no devolvió los datos de la orden.'},
                    status=status.HTTP_502_BAD_GATEWAY
                )

            pago.mercadopago_order_id = order_id
            pago.mercadopago_checkout_url = checkout_url
            pago.mercadopago_status = datos.get('status', 'created')

            pago.save(update_fields=[
                'mercadopago_order_id',
                'mercadopago_checkout_url',
                'mercadopago_status'
            ])

            return Response({
                'pago_id': pago.id,
                'order_id': order_id,
                'checkout_url': checkout_url
            }, status=status.HTTP_201_CREATED)

        except Exception as exc:
            logger.error(
                'Excepción al crear orden en Mercado Pago. '
                'pago_id=%s tipo=%s',
                pago.id,
                type(exc).__name__
            )

            return Response(
                {'error': 'Error al comunicarse con Mercado Pago.'},
                status=status.HTTP_502_BAD_GATEWAY
            )


class MercadoPagoWebhookAPIView(APIView):

    permission_classes = [AllowAny]

    @extend_schema(
        summary='Procesar notificaciones de Mercado Pago',
        request=None,
        description=(
            'Valida la firma y vigencia de la notificación, verifica '
            'la referencia y el monto de la orden, y actualiza el pago.'
        ),
        responses={
            200: OpenApiResponse(
                description='Notificación procesada o evento ignorado.',
            ),
            400: OpenApiResponse(description='Notificación inválida.'),
            401: OpenApiResponse(description='Firma o timestamp inválido.'),
            502: OpenApiResponse(description='Error procesando la notificación.'),
            503: OpenApiResponse(description='Webhook no configurado.'),
        },
    )
    def post(self, request):

        secret = settings.MERCADOPAGO_WEBHOOK_SECRET

        if not secret:
            return Response(
                {'error': 'Webhook no configurado.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        data_id = request.query_params.get('data.id')
        request_id = request.headers.get('x-request-id')
        signature = request.headers.get('x-signature', '')

        if not data_id or not request_id or not signature:
            return Response(
                {'error': 'Notificación incompleta.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            WebhookSignatureValidator.validate(
                signature,
                request_id,
                data_id,
                secret,
            )
        except InvalidWebhookSignatureError:
            logger.warning(
                "Webhook de Mercado Pago rechazado: firma inválida. "
                "data_id=%s request_id_present=%s",
                data_id,
                bool(request_id),
            )

            return Response(
                {"error": "Firma no válida."}, status=status.HTTP_401_UNAUTHORIZED
            )

        partes = {}

        for parte in signature.split(","):
            clave, separador, valor = parte.strip().partition("=")

            if separador:
                partes[clave] = valor

        ts = partes.get("ts")

        if not ts:
            logger.warning(
                "Webhook de Mercado Pago rechazado: timestamp ausente. " "data_id=%s",
                data_id,
            )

            return Response(
                {"error": "Timestamp inválido."}, status=status.HTTP_401_UNAUTHORIZED
            )

        # Ventana de seguridad: máximo 5 minutos de antigüedad
        # y máximo 1 minuto de tolerancia para timestamps futuros.
        try:
            timestamp_ms = int(ts) * 1000
        except (TypeError, ValueError):
            logger.warning(
                "Webhook de Mercado Pago rechazado: formato de timestamp inválido. "
                "data_id=%s",
                data_id,
            )

            return Response(
                {"error": "Timestamp inválido."}, status=status.HTTP_401_UNAUTHORIZED
            )

        ahora_ms = int(timezone.now().timestamp() * 1000)

        if timestamp_ms < ahora_ms - 300000 or timestamp_ms > ahora_ms + 60000:
            diferencia_ms = timestamp_ms - ahora_ms

            logger.warning(
                "Webhook de Mercado Pago rechazado: timestamp fuera de ventana. "
                "data_id=%s diferencia_ms=%s",
                data_id,
                diferencia_ms,
            )

            return Response(
                {"error": "Notificación fuera de la ventana temporal."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if request.query_params.get('type') != 'order':
            return Response({'mensaje': 'Evento ignorado.'})

        try:
            sdk = mercadopago.SDK(
                settings.MERCADOPAGO_ACCESS_TOKEN
            )

            respuesta = sdk.order().get(data_id)

            if not respuesta.is_success:
                return Response(
                    {'error': 'No se pudo consultar la orden.'},
                    status=status.HTTP_502_BAD_GATEWAY
                )

            orden = respuesta.get('response', {})

            if str(orden.get('id')) != str(data_id):
                return Response(
                    {'error': 'La orden consultada no coincide.'},
                    status=status.HTTP_400_BAD_REQUEST
                )

            referencia = orden.get('external_reference', '')

            if not referencia.startswith('servihome_pago_'):
                return Response({'mensaje': 'Orden ignorada.'})

            pago_id = referencia.replace(
                'servihome_pago_', '',
                1
            )

            with transaction.atomic():

                pago = Pago.objects.select_for_update().filter(
                    pk=pago_id,
                    mercadopago_order_id=data_id,
                    metodo='pasarela'
                ).first()

                if not pago:
                    return Response({'mensaje': 'Pago no encontrado.'})

                if referencia != f'servihome_pago_{pago.pk}':
                    return Response(
                        {'error': 'Referencia no válida.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                monto_orden = Decimal(
                    str(orden.get('total_amount', '0'))
                ).quantize(Decimal('0.01'))

                monto_pago = pago.monto_total.quantize(
                    Decimal('0.01')
                )

                if monto_orden != monto_pago:
                    return Response(
                        {'error': 'El monto de la orden no coincide.'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                estado_mp = orden.get('status', '')
                detalle_mp = orden.get('status_detail', '')

                pago.mercadopago_status = estado_mp

                if estado_mp == 'refunded':
                    pago.estado = 'reembolsado'

                elif (
                    estado_mp == 'processed'
                    and detalle_mp == 'accredited'
                ):
                    if pago.estado == 'pendiente':
                        pago.estado = 'pagado'

                        if not pago.fecha_pago:
                            pago.fecha_pago = timezone.now()

                elif estado_mp in ('failed', 'canceled'):
                    if pago.estado == 'pendiente':
                        pago.estado = 'fallido'

                pago.save(update_fields=[
                    'estado',
                    'fecha_pago',
                    'mercadopago_status'
                ])

            return Response({'mensaje': 'Notificación procesada.'})

        except Exception:
            return Response(
                {'error': 'Error procesando la notificación.'},
                status=status.HTTP_502_BAD_GATEWAY
            )

class MisPagosListAPIView(generics.ListAPIView):

    serializer_class = PagoSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):

        perfil = get_object_or_404(
            Perfil,
            usuario=self.request.user
        )

        pagos = Pago.objects.select_related(
            'solicitud__cliente__usuario',
            'solicitud__profesional__usuario'
        )

        if self.request.user.is_staff:
            return pagos

        if perfil.rol == 'cliente':
            return pagos.filter(
                solicitud__cliente=perfil
            )

        if perfil.rol == 'profesional':
            return pagos.filter(
                solicitud__profesional=perfil
            )

        if self.request.user.is_staff:
            return pagos

        raise PermissionDenied(
            'No tienes permisos para consultar estos pagos.'
        )


@extend_schema(
    summary='Actualizar estado de un pago',
    description=(
        'Actualiza el estado de un pago. Desde pendiente se permite '
        'pagado o fallido; desde pagado se permite reembolsado. '
        'Los pagos por pasarela solo se confirman mediante el webhook '
        'verificado de Mercado Pago.'
    ),
    request=inline_serializer(
        name='PagoEstadoRequest',
        fields={
            'estado': serializers.ChoiceField(
                choices=['pendiente', 'pagado', 'fallido', 'reembolsado']
            ),
        },
    ),
    responses={200: PagoSerializer},
)
class PagoEstadoAPIView(APIView):

    permission_classes = [IsAdminUser]

    def patch(self, request, pk):

        pago = get_object_or_404(
            Pago,
            pk=pk
        )

        nuevo_estado = request.data.get('estado')

        transiciones = {
            'pendiente': ['pagado', 'fallido'],
            'pagado': ['reembolsado'],
            'fallido': [],
            'reembolsado': [],
        }

        if nuevo_estado not in transiciones.get(pago.estado, []):
            raise ValidationError(
                'La transición de estado no está permitida.'
            )

        if pago.metodo == 'pasarela' and nuevo_estado == 'pagado':
            raise ValidationError(
                'Los pagos por pasarela solo pueden confirmarse mediante '
                'la notificación verificada de Mercado Pago.'
            )

        pago.estado = nuevo_estado

        if nuevo_estado == 'pagado':
            from django.utils import timezone
            pago.fecha_pago = timezone.now()

        pago.save()

        return Response(
            PagoSerializer(pago).data,
            status=status.HTTP_200_OK
        )
@extend_schema(
    summary='Descargar factura PDF de un pago',
    description=(
        'Permite descargar la factura en PDF de un pago confirmado. '
        'Solo puede acceder el cliente o profesional titular, o un administrador.'
    ),
    responses={
        200: OpenApiResponse(
            response=OpenApiTypes.BINARY,
            description='Archivo PDF de la factura.',
        ),
    },
)
class FacturaPDFAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        pago = get_object_or_404(
            Pago.objects.select_related(
                'solicitud__cliente__usuario',
                'solicitud__profesional__usuario',
                'solicitud__servicio__categoria',
            ),
            pk=pk
        )

        # El administrador puede consultar cualquier factura.
        if request.user.is_staff:
            pass

        else:
            perfil = get_object_or_404(
                Perfil,
                usuario=request.user
            )

            # El cliente solo puede descargar sus propias facturas.
            if perfil.rol == 'cliente':
                if pago.solicitud.cliente_id != perfil.id:
                    raise PermissionDenied(
                        'No tienes permiso para consultar esta factura.'
                    )

            elif perfil.rol == 'profesional':
                if pago.solicitud.profesional_id != perfil.id:
                    raise PermissionDenied(
                        'No tienes permiso para consultar esta factura.'
                    )

            else:
                raise PermissionDenied(
                    'No tienes permiso para descargar esta factura.'
                )



        if pago.estado != 'pagado':
            raise ValidationError(
                'Solo se pueden generar facturas de pagos confirmados.'
            )

        solicitud = pago.solicitud
        cliente = solicitud.cliente
        profesional = solicitud.profesional

        respuesta = HttpResponse(
            content_type='application/pdf'
        )
        respuesta['Content-Disposition'] = (
            f'attachment; filename="factura_servihome_{pago.pk}.pdf"'
        )

        documento = SimpleDocTemplate(
            respuesta,
            pagesize=letter,
            rightMargin=20 * mm,
            leftMargin=20 * mm,
            topMargin=20 * mm,
            bottomMargin=20 * mm,
        )

        estilos = getSampleStyleSheet()

        titulo = ParagraphStyle(
            'TituloFactura',
            parent=estilos['Title'],
            textColor=colors.HexColor('#174A7E'),
            fontSize=20,
            spaceAfter=12,
        )

        contenido = []

        contenido.append(
            Paragraph('SERVIHOME', titulo)
        )

        contenido.append(
            Paragraph(
                f'Comprobante de pago N.º {pago.pk}',
                estilos['Heading2']
            )
        )

        contenido.append(
            Paragraph(
                f'Fecha de emisión: {timezone.localtime().strftime("%d/%m/%Y %H:%M")}',
                estilos['Normal']
            )
        )

        contenido.append(Spacer(1, 15))

        datos = [
            ['INFORMACIÓN DEL CLIENTE', ''],
            [
                'Nombre',
                f'{cliente.usuario.first_name} {cliente.usuario.last_name}'.strip()
                or cliente.usuario.username
            ],
            ['Correo', cliente.usuario.email or 'No registrado'],
            ['Teléfono', cliente.telefono or 'No registrado'],
            ['', ''],
            ['INFORMACIÓN DEL PROFESIONAL', ''],
            [
                'Nombre',
                f'{profesional.usuario.first_name} {profesional.usuario.last_name}'.strip()
                or profesional.usuario.username
            ],
            ['Teléfono', profesional.telefono or 'No registrado'],
            ['', ''],
            ['DETALLE DEL SERVICIO', ''],
            ['Servicio', solicitud.servicio.nombre],
            ['Categoría', solicitud.servicio.categoria.nombre],
            ['Descripción', solicitud.descripcion],
            ['Dirección', solicitud.direccion_servicio],
            ['', ''],
            ['DETALLE DEL PAGO', ''],
            ['Método de pago', pago.get_metodo_display()],
            ['Referencia', pago.referencia or 'No registrada'],
            [
                'Fecha del pago',
                timezone.localtime(pago.fecha_pago).strftime('%d/%m/%Y %H:%M')
                if pago.fecha_pago else 'No registrada'
            ],
            ['Estado', pago.get_estado_display()],
            [
                'Valor total',
                f'$ {pago.monto_total:,.2f} COP'
            ],
            [
                f'Comisión ServiHome ({pago.porcentaje_comision}%)',
                f'$ {pago.monto_comision:,.2f} COP'
            ],
            [
                'Valor para el profesional',
                f'$ {pago.monto_profesional:,.2f} COP'
            ],
        ]

        tabla = Table(
            datos,
            colWidths=[65 * mm, 105 * mm]
        )

        tabla.setStyle(
            TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#174A7E')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('SPAN', (0, 0), (-1, 0)),
                ('BACKGROUND', (0, 5), (-1, 5), colors.HexColor('#174A7E')),
                ('TEXTCOLOR', (0, 5), (-1, 5), colors.white),
                ('SPAN', (0, 5), (-1, 5)),
                ('BACKGROUND', (0, 10), (-1, 10), colors.HexColor('#174A7E')),
                ('TEXTCOLOR', (0, 10), (-1, 10), colors.white),
                ('SPAN', (0, 10), (-1, 10)),
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTNAME', (0, 5), (-1, 5), 'Helvetica-Bold'),
                ('FONTNAME', (0, 10), (-1, 10), 'Helvetica-Bold'),
                ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor('#F4F6F8')),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#D5DDE5')),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 8),
                ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                ('TOPPADDING', (0, 0), (-1, -1), 7),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
            ])
        )

        contenido.append(tabla)
        contenido.append(Spacer(1, 20))

        contenido.append(
            Paragraph(
                'Este documento es un comprobante de pago generado por ServiHome. '
                'No constituye una factura electrónica validada por la DIAN.',
                estilos['Italic']
            )
        )

        documento.build(contenido)

        return respuesta
class EsAdminOFinanzas(BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        perfil = getattr(request.user, 'perfil', None)

        return (
            request.user.is_staff
            or (perfil and perfil.rol == 'finanzas')
        )
@extend_schema(
    tags=['Finanzas'],
    summary='Consultar resumen financiero',
    description=(
        'Devuelve los totales financieros y su agrupacion '
        'por el periodo seleccionado.'
    ),
    parameters=[
        OpenApiParameter(
            name='periodo',
            description='Periodo de agrupacion de los datos.',
            required=False,
            type=str,
            enum=['dia', 'semana', 'mes', 'ano'],
        )
    ],
    responses={200: FinanzasResumenSerializer},
)
class FinanzasResumenAPIView(APIView):
    permission_classes = [EsAdminOFinanzas]

    def get(self, request):
        periodo = request.query_params.get('periodo', 'mes')

        truncaciones = {
            'dia': TruncDate,
            'semana': TruncWeek,
            'mes': TruncMonth,
            'ano': TruncYear,
        }

        ventanas = {
            'dia': timedelta(days=30),
            'semana': timedelta(weeks=12),
            'mes': timedelta(days=365),
            'ano': timedelta(days=365 * 5),
        }

        if periodo not in truncaciones:
            return Response(
                {
                    'error': (
                        'Periodo no válido. Usa: dia, semana, mes o ano.'
                    )
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        ahora = timezone.now()
        fecha_inicio = ahora - ventanas[periodo]

        pagos = Pago.objects.filter(
            estado='pagado',
            fecha_pago__isnull=False
        )

        # Resumen general de todos los pagos confirmados.
        resumen = pagos.aggregate(
            total_pagado=Sum('monto_total', default=0),
            ganancia_servihome=Sum('monto_comision', default=0),
            total_profesionales=Sum('monto_profesional', default=0),
            cantidad_pagos=Count('id')
        )

        # Datos agrupados para las gráficas.
        datos = (
            pagos.filter(
                fecha_pago__gte=fecha_inicio,
                fecha_pago__lte=ahora
            )
            .annotate(periodo=truncaciones[periodo]('fecha_pago'))
            .values('periodo')
            .annotate(
                total_pagado=Sum('monto_total', default=0),
                ganancia_servihome=Sum('monto_comision', default=0),
                total_profesionales=Sum('monto_profesional', default=0),
                cantidad_pagos=Count('id')
            )
            .order_by('periodo')
        )

        resultados = []

        for dato in datos:
            fecha = dato['periodo']

            resultados.append({
                'periodo': (
                    fecha.date().isoformat()
                    if hasattr(fecha, 'date')
                    else fecha.isoformat()
                ),
                'total_pagado': dato['total_pagado'],
                'ganancia_servihome': dato['ganancia_servihome'],
                'total_profesionales': dato['total_profesionales'],
                'cantidad_pagos': dato['cantidad_pagos'],
            })

        return Response({
            'resumen': resumen,
            'periodo_seleccionado': periodo,
            'datos': resultados,
        })

@extend_schema(
    tags=['Estadisticas'],
    summary='Consultar estadisticas generales',
    description=(
        'Devuelve resumen de solicitudes, profesionales, ofertas '
        'y servicios mas solicitados.'
    ),
    responses={200: EstadisticasGeneralesSerializer},
)
class EstadisticasGeneralesAPIView(APIView):
    permission_classes = [EsAdminOFinanzas]

    def get(self, request):

        # Solicitudes agrupadas por estado.
        solicitudes = dict(
            SolicitudServicio.objects
            .values('estado')
            .annotate(cantidad=Count('id'))
            .values_list('estado', 'cantidad')
        )

        solicitudes_por_estado = [
            {
                'estado': estado,
                'cantidad': solicitudes.get(estado, 0)
            }
            for estado, _ in SolicitudServicio.ESTADOS
        ]

        # Total de servicios completados.
        servicios_completados = SolicitudServicio.objects.filter(
            estado='completada'
        ).count()

        # Profesionales agrupados por estado de verificación.
        profesionales = dict(
            Perfil.objects
            .filter(rol='profesional')
            .values('estado_verificacion')
            .annotate(cantidad=Count('id'))
            .values_list('estado_verificacion', 'cantidad')
        )

        profesionales_por_verificacion = [
            {
                'estado': estado,
                'cantidad': profesionales.get(estado, 0)
            }
            for estado, _ in Perfil.ESTADOS_VERIFICACION
        ]

        # Ofertas agrupadas por estado de aprobación.
        ofertas = dict(
            ServicioProfesional.objects
            .values('estado_aprobacion')
            .annotate(cantidad=Count('id'))
            .values_list('estado_aprobacion', 'cantidad')
        )

        ofertas_por_estado = [
            {
                'estado': estado,
                'cantidad': ofertas.get(estado, 0)
            }
            for estado, _ in ServicioProfesional.ESTADOS_APROBACION
        ]

        # Cinco servicios con más solicitudes.
        servicios_mas_solicitados = list(
            SolicitudServicio.objects
            .values('servicio__nombre')
            .annotate(cantidad=Count('id'))
            .order_by('-cantidad', 'servicio__nombre')[:5]
        )

        return Response({
            'solicitudes_por_estado': solicitudes_por_estado,
            'servicios_completados': servicios_completados,
            'profesionales_por_verificacion': (
                profesionales_por_verificacion
            ),
            'ofertas_por_estado': ofertas_por_estado,
            'servicios_mas_solicitados': servicios_mas_solicitados,
        })


class IncidenteCreateAPIView(generics.CreateAPIView):
    serializer_class = IncidenteSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        perfil = get_object_or_404(
            Perfil,
            usuario=self.request.user
        )

        solicitud = serializer.validated_data['solicitud']

        if perfil.rol != 'cliente':
            raise PermissionDenied(
                'Solo los clientes pueden reportar incidentes.'
            )

        if solicitud.cliente_id != perfil.id:
            raise PermissionDenied(
                'No puedes reportar incidentes en solicitudes ajenas.'
            )

        incidente = serializer.save(reportado_por=perfil)

        Usuario = get_user_model()

        administradores = Usuario.objects.filter(
            is_superuser=True,
            is_active=True
        ).exclude(email='')

        asunto = 'Nuevo incidente reportado - ServiHome'

        mensaje = (
            'Hola administrador,\n\n'
            'Se ha reportado un nuevo incidente en ServiHome.\n\n'
            f'Número de incidente: {incidente.pk}\n'
            f'Número de solicitud: {solicitud.pk}\n'
            f'Servicio: {solicitud.servicio.nombre}\n'
            f'Cliente: {perfil.usuario.username}\n'
            f'Tipo de incidente: {incidente.tipo}\n'
            f'Descripción: {incidente.descripcion}\n\n'
            'Ingresa al panel de administración de ServiHome '
            'para revisar el incidente.\n\n'
            'Equipo ServiHome'
        )

        for administrador in administradores:
            transaction.on_commit(
                lambda email=administrador.email: enviar_correo(
                    destinatario=email,
                    asunto=asunto,
                    mensaje=mensaje,
                )
            )


class IncidentesAdminListAPIView(generics.ListAPIView):
    serializer_class = IncidenteSerializer
    permission_classes = [IsAdminUser]

    def get_queryset(self):
        return Incidente.objects.select_related(
            'solicitud',
            'reportado_por',
        ).order_by('-fecha_creacion')




class IncidenteAdminDetailAPIView(generics.UpdateAPIView):
    serializer_class = IncidenteAdminSerializer
    permission_classes = [IsAdminUser]

    queryset = Incidente.objects.select_related(
        'solicitud',
        'reportado_por__usuario',
        'solicitud__servicio',
    )

    http_method_names = ['patch', 'head', 'options']

    def perform_update(self, serializer):
        incidente = self.get_object()

        estado_anterior = incidente.estado
        respuesta_anterior = incidente.respuesta_administrador

        incidente = serializer.save()

        if (
            incidente.estado != estado_anterior
            or incidente.respuesta_administrador != respuesta_anterior
        ):
            destinatario = incidente.reportado_por.usuario

            estados = {
                'pendiente': 'Pendiente',
                'en_revision': 'En revisión',
                'resuelto': 'Resuelto',
                'rechazado': 'Rechazado',
            }

            mensaje_estado = ''

            if incidente.estado != estado_anterior:
                mensaje_estado += (
                    f'Estado anterior: '
                    f'{estados.get(estado_anterior, estado_anterior)}\n'
                )

            mensaje_estado += (
                f'Estado actual: '
                f'{estados.get(incidente.estado, incidente.estado)}\n'
            )

            asunto = 'Actualización de tu incidente - ServiHome'

            mensaje = (
                f'Hola {destinatario.username},\n\n'
                'El administrador ha actualizado tu incidente '
                'en ServiHome.\n\n'
                f'Número de incidente: {incidente.pk}\n'
                f'Servicio: {incidente.solicitud.servicio.nombre}\n'
                f'{mensaje_estado}\n'
                f'Respuesta del administrador: '
                f'{incidente.respuesta_administrador or "Sin respuesta adicional."}\n\n'
                'Ingresa a ServiHome para consultar los detalles.\n\n'
                'Equipo ServiHome'
            )

            transaction.on_commit(
                lambda: enviar_correo(
                    destinatario=destinatario.email,
                    asunto=asunto,
                    mensaje=mensaje,
                )
            )


@extend_schema(
    tags=['Privacidad'],
    summary='Registrar consentimiento de cookies',
    description=(
        'Registra las preferencias de cookies del visitante. '
        'Las cookies necesarias deben permanecer activadas.'
    ),
    request=ConsentimientoCookiesSerializer,
    responses={201: ConsentimientoCookiesSerializer},
)
class ConsentimientoCookiesAPIView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ConsentimientoCookiesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        usuario = request.user if request.user.is_authenticated else None

        identificador_recibido = request.data.get("identificador_visitante")

        try:
            identificador_visitante = (
                uuid.UUID(str(identificador_recibido))
                if identificador_recibido
                else uuid.uuid4()
            )
        except (ValueError, TypeError, AttributeError):
            identificador_visitante = uuid.uuid4()

        consentimiento = serializer.save(
            usuario=usuario,
            identificador_visitante=identificador_visitante,
            version_politica="1.0",
        )

        return Response(
            ConsentimientoCookiesSerializer(consentimiento).data,
            status=status.HTTP_201_CREATED,
        )
