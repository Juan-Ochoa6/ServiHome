
import { useState } from 'react';
import { crearPagoMercadoPago } from '../services/catalogo.js';
import { formatearFecha, formatearPrecio } from '../utils/formato.js';
import { CLASE_ESTADO_PAGO, ETIQUETAS_PAGO, METODOS_PAGO } from '../utils/etiquetas.js';
import BotonArchivo from './BotonArchivo.jsx';
import Mensaje from './Mensaje.jsx';

const AVISO_POR_ESTADO = {
  pendiente: 'Esperando la confirmación de ServiHome.',
  fallido: 'No se pudo confirmar el pago.',
  reembolsado: 'El pago fue reembolsado.',
};

// Solo se muestra en solicitudes completadas.
function PagoSolicitud({
  solicitud,
  pago,
  esCliente,
  onCambio,
  actualizando,
}) {
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState('');

  async function pagarConMercadoPago() {
    setError('');
    setEnviando(true);

    try {
      const respuesta = await crearPagoMercadoPago(solicitud.id);

      if (!respuesta.checkout_url) {
        throw new Error('El servidor no devolvió el enlace de pago.');
      }

      window.location.assign(respuesta.checkout_url);
    } catch (err) {
      setError(err.message);
      setEnviando(false);
    }
  }

  if (pago) {
    return (
      <div className="subbloque">
        <div className="tarjeta-panel-cabecera">
          <h4>Pago</h4>
          <span className={`estado-solicitud ${CLASE_ESTADO_PAGO[pago.estado] ?? ''}`}>
            {ETIQUETAS_PAGO[pago.estado] ?? pago.estado}
          </span>
        </div>

        <dl className="datos-panel">
          <dt>Valor total</dt>
          <dd>{formatearPrecio(pago.monto_total)}</dd>
          <dt>Método</dt>
          <dd>{METODOS_PAGO[pago.metodo] ?? pago.metodo}</dd>

          {!esCliente && (
            <>
              <dt>Comisión ({Number(pago.porcentaje_comision)} %)</dt>
              <dd>{formatearPrecio(pago.monto_comision)}</dd>
              <dt>Recibes</dt>
              <dd>{formatearPrecio(pago.monto_profesional)}</dd>
            </>
          )}

          {pago.fecha_pago && (
            <>
              <dt>Fecha de pago</dt>
              <dd>{formatearFecha(pago.fecha_pago)}</dd>
            </>
          )}
        </dl>

        {AVISO_POR_ESTADO[pago.estado] && (
          <p>{AVISO_POR_ESTADO[pago.estado]}</p>
        )}

        {pago.estado === 'pendiente' && (
          <div className="solicitud-acciones">
            <button
              type="button"
              className="boton-secundario"
              onClick={onCambio}
              disabled={actualizando}
            >
              {actualizando ? 'Consultando…' : 'Actualizar estado del pago'}
            </button>
          </div>
        )}

        {pago.estado === 'pagado' && (
          <div className="solicitud-acciones">
            <BotonArchivo
              ruta={`/api/pagos/${pago.id}/factura/`}
              className="boton-secundario"
            >
              Descargar factura PDF
            </BotonArchivo>
          </div>
        )}
      </div>
    );
  }

  if (!esCliente) {
    return (
      <div className="subbloque">
        <h4>Pago</h4>
        <p>El cliente aún no ha realizado el pago.</p>
      </div>
    );
  }

  return (
    <div className="subbloque">
      <h4>Realizar pago</h4>

      <p>
        Valor del servicio:{' '}
        <strong>{formatearPrecio(solicitud.precio_acordado)}</strong>.
      </p>

      <p>
        Realiza tu pago de forma segura mediante Mercado Pago.
      </p>

      <button
        type="button"
        className="boton-contactar"
        onClick={pagarConMercadoPago}
        disabled={enviando}
      >
        {enviando ? 'Conectando con Mercado Pago…' : 'Pagar con Mercado Pago'}
      </button>

      <Mensaje tipo="error">{error}</Mensaje>
    </div>
  );
}

export default PagoSolicitud;
