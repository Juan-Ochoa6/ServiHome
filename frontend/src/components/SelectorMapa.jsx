import { useState } from 'react';
import { MapContainer, TileLayer, Marker, useMapEvents } from 'react-leaflet';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

const marcador = L.divIcon({
  className: 'marcador-servihome',
  html: '<div style="background:#23865b;width:22px;height:22px;border:3px solid white;border-radius:50%;box-shadow:0 1px 6px #333"></div>',
  iconSize: [28, 28],
  iconAnchor: [14, 14],
});

function SelectorClic({ posicion, onSeleccionar }) {
  useMapEvents({
    click(evento) {
      onSeleccionar({
        lat: Number(evento.latlng.lat.toFixed(7)),
        lng: Number(evento.latlng.lng.toFixed(7)),
      });
    },
  });

  return posicion ? (
    <Marker position={[posicion.lat, posicion.lng]} icon={marcador} />
  ) : null;
}

export default function SelectorMapa({ posicion, onSeleccionar }) {
  const [centro] = useState([4.65, -74.1]);

  return (
    <div className="selector-mapa">
      <p>Haz clic en el mapa para señalar dónde se realizará el servicio.</p>
      <MapContainer
        center={posicion ? [posicion.lat, posicion.lng] : centro}
        zoom={posicion ? 16 : 6}
        scrollWheelZoom
        style={{ height: '350px', width: '100%', borderRadius: '12px' }}
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <SelectorClic posicion={posicion} onSeleccionar={onSeleccionar} />
      </MapContainer>
      {posicion ? (
        <p className="coordenadas-mapa">
          Ubicación seleccionada: {posicion.lat}, {posicion.lng}
        </p>
      ) : (
        <p className="coordenadas-mapa">Aún no has seleccionado un punto.</p>
      )}
    </div>
  );
}
