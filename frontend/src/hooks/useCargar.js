
import { useCallback, useEffect, useState } from 'react';

// Carga datos de una función de la API.
// "funcion" debe ser estable (una función definida a nivel de módulo).
// "intervalo" permite actualizar los datos automáticamente en milisegundos.
export function useCargar(funcion, intervalo = 0) {
  const [estado, setEstado] = useState({
    datos: null,
    error: '',
    cargando: true,
  });
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let cancelado = false;
    let temporizador;

    async function cargar() {
      try {
        const datos = await funcion();

        if (!cancelado) {
          setEstado({
            datos,
            error: '',
            cargando: false,
          });
        }
      } catch (err) {
        if (!cancelado) {
          setEstado((actual) => ({
            datos: actual.datos,
            error: err.message,
            cargando: false,
          }));
        }
      } finally {
        if (!cancelado && intervalo > 0) {
          temporizador = setTimeout(cargar, intervalo);
        }
      }
    }

    cargar();

    return () => {
      cancelado = true;
      clearTimeout(temporizador);
    };
  }, [funcion, version, intervalo]);

  const recargar = useCallback(() => {
    setEstado((actual) => ({
      ...actual,
      cargando: true,
      error: '',
    }));

    setVersion((actual) => actual + 1);
  }, []);

  return { ...estado, recargar };
}
