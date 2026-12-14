
import { Link } from 'react-router-dom';

function Terminos({ mostrarVolver = true }) {
  return (
    <section className="pagina-legal">
      <div className="legal-contenido">
        <span className="legal-etiqueta">SERVIHOME</span>

        <h1 id="titulo-modal-terminos">Términos y condiciones</h1>

        <p className="legal-actualizacion">
          Versión académica 1.0 | Noviembre de 2026
        </p>

        <p>
          Bienvenido a ServiHome. Este documento presenta las condiciones
          propuestas para el uso de nuestra plataforma digital, cuyo
          propósito es facilitar la contratación de servicios para el hogar
          entre clientes y profesionales independientes.
        </p>

        <p>
          <strong>Importante:</strong> estos términos corresponden a una
          versión académica del proyecto ServiHome. Algunas funcionalidades
          y procedimientos, especialmente los relacionados con los pagos,
          se encuentran sujetos a implementación y ajustes.
        </p>

        <h2>1. ¿Qué es ServiHome?</h2>
        <p>
          ServiHome es una plataforma digital que facilita la conexión
          entre personas que necesitan servicios para el hogar y
          profesionales independientes que ofrecen dichos servicios.
        </p>
        <p>
          La plataforma permite consultar servicios, revisar perfiles
          profesionales, enviar solicitudes, gestionar contrataciones,
          realizar pagos mediante los mecanismos habilitados y compartir
          evaluaciones sobre las experiencias.
        </p>
        <p>
          ServiHome facilita la interacción y gestión de las operaciones
          entre clientes y profesionales, sin ejecutar directamente los
          trabajos domésticos ofrecidos.
        </p>

        <h2>2. Aceptación de los términos</h2>
        <p>
          El registro y utilización de las funcionalidades de ServiHome
          implica que el usuario conoce y acepta las condiciones descritas
          en este documento.
        </p>
        <p>
          La aceptación de estos términos no reemplaza la autorización
          para el tratamiento de datos personales ni las preferencias de
          cookies, que se gestionan mediante mecanismos independientes.
        </p>

        <h2>3. Registro y cuentas de usuario</h2>
        <p>
          Para utilizar determinadas funcionalidades es necesario crear
          una cuenta y proporcionar información veraz, actualizada y
          suficiente.
        </p>
        <ul>
          <li>Mantener la confidencialidad de las credenciales.</li>
          <li>No compartir la cuenta con terceros.</li>
          <li>Actualizar los datos cuando sea necesario.</li>
          <li>No utilizar la cuenta para actividades fraudulentas o ilegales.</li>
          <li>Informar sobre cualquier uso no autorizado.</li>
        </ul>
        <p>
          Cada usuario es responsable de las actividades realizadas desde
          su cuenta, sin perjuicio de las medidas de seguridad que pueda
          ofrecer la plataforma.
        </p>

        <h2>4. Tipos de usuarios</h2>

        <h3>Clientes</h3>
        <p>
          Personas que utilizan la plataforma para consultar servicios,
          revisar perfiles profesionales, enviar solicitudes y contratar
          trabajos para su hogar.
        </p>

        <h3>Profesionales</h3>
        <p>
          Personas que ofrecen sus conocimientos y servicios mediante
          la plataforma, reciben solicitudes y realizan los trabajos
          que acuerdan con los clientes.
        </p>

        <h3>Administradores</h3>
        <p>
          Usuarios encargados de gestionar y supervisar el funcionamiento
          de la plataforma, revisar información, administrar cuentas y
          atender determinadas situaciones relacionadas con solicitudes,
          pagos e incidentes.
        </p>

        <h2>5. Obligaciones de los clientes</h2>
        <p>Los clientes se comprometen a:</p>
        <ul>
          <li>Proporcionar información correcta al solicitar un servicio.</li>
          <li>Describir claramente el trabajo que necesitan.</li>
          <li>Respetar los acuerdos establecidos con los profesionales.</li>
          <li>Realizar los pagos correspondientes a los servicios contratados.</li>
          <li>Mantener un trato respetuoso con los profesionales.</li>
          <li>Informar sobre incumplimientos o inconvenientes relacionados con los servicios.</li>
        </ul>

        <h2>6. Obligaciones de los profesionales</h2>
        <p>Los profesionales se comprometen a:</p>
        <ul>
          <li>Proporcionar información veraz sobre su identidad y servicios.</li>
          <li>Publicar ofertas y precios de manera clara.</li>
          <li>Atender responsablemente las solicitudes que acepten.</li>
          <li>Cumplir los acuerdos establecidos con los clientes.</li>
          <li>Mantener un trato respetuoso.</li>
          <li>Informar oportunamente sobre retrasos o inconvenientes.</li>
          <li>Contar con los conocimientos y herramientas necesarios para realizar los trabajos ofrecidos.</li>
        </ul>

        <h2>7. Perfiles, ofertas y verificación</h2>
        <p>
          Los profesionales podrán publicar información relacionada con
          sus servicios, experiencia, disponibilidad y precios.
        </p>
        <p>
          ServiHome contempla mecanismos de revisión de perfiles y
          documentación para mejorar la confianza de los usuarios.
          La verificación de información no constituye una garantía
          absoluta sobre la calidad del trabajo o el resultado del servicio.
        </p>

        <h2>8. Solicitudes y contratación de servicios</h2>
        <p>
          Los clientes podrán enviar solicitudes a los profesionales
          mediante las funcionalidades disponibles en ServiHome.
        </p>
        <p>
          La contratación estará sujeta a la aceptación de las condiciones
          particulares del servicio, incluyendo su alcance, precio,
          disponibilidad y demás acuerdos aplicables.
        </p>
        <p>
          ServiHome facilita la gestión de estas interacciones, pero los
          profesionales son quienes ejecutan los trabajos que ofrecen.
        </p>

        <h2>9. Precios, pagos y comisión de ServiHome</h2>
        <p>
          Los precios de los servicios deberán informarse de manera clara
          antes de que el cliente confirme su contratación.
        </p>

        <h3>9.1. Medios de pago</h3>
        <p>
          ServiHome contempla la integración de medios de pago electrónicos
          para facilitar las transacciones entre clientes y profesionales.
          El proyecto tiene prevista la utilización de Mercado Pago,
          cuyo funcionamiento definitivo se encuentra sujeto a la
          implementación técnica correspondiente.
        </p>

        <h3>9.2. Verificación de pagos</h3>
        <p>
          El modelo propuesto contempla que el administrador pueda
          supervisar y verificar que el pago de un servicio se haya
          realizado correctamente.
        </p>
        <p>
          La confirmación deberá apoyarse en información verificable
          de la transacción y no únicamente en comprobantes o capturas
          aportadas por los usuarios.
        </p>

        <h3>9.3. Comisión de ServiHome</h3>
        <p>
          El modelo económico propuesto contempla una comisión del
          <strong> 10 % del valor del servicio realizado</strong>,
          destinada a ServiHome por facilitar la conexión, gestión
          y contratación mediante la plataforma.
        </p>
        <p>
          El 90 % restante correspondería al profesional que presta
          el servicio.
        </p>
        <p>
          Por ejemplo, para un servicio de $100.000 COP, la distribución
          propuesta sería:
        </p>
        <ul>
          <li>ServiHome: $10.000 COP (10 %).</li>
          <li>Profesional: $90.000 COP (90 %).</li>
        </ul>
        <p>
          Estos porcentajes representan el modelo económico previsto
          para el proyecto académico. Su aplicación efectiva dependerá
          de la definición del procedimiento de cobro, liquidación
          y transferencia de los recursos.
        </p>

        <h2>10. Cancelaciones, incumplimientos y reembolsos</h2>
        <p>
          Los clientes y profesionales deberán respetar los acuerdos
          establecidos para la prestación de cada servicio.
        </p>
        <p>
          En caso de cancelación, retraso o incumplimiento, las partes
          deberán informar oportunamente la situación mediante los
          canales disponibles.
        </p>
        <p>
          ServiHome contempla establecer procedimientos para revisar
          estos casos y facilitar su solución. Los plazos, condiciones
          de cancelación, penalizaciones y reembolsos deberán definirse
          antes de implementar una política definitiva, respetando
          los derechos de los consumidores y las normas aplicables.
        </p>

        <h2>11. Calificaciones y reseñas</h2>
        <p>
          Los clientes podrán calificar y dejar comentarios sobre
          los servicios recibidos, de acuerdo con las funcionalidades
          disponibles.
        </p>
        <p>
          Las reseñas deberán corresponder a experiencias reales y
          expresarse de manera respetuosa. No se permitirá publicar
          contenido ofensivo, falso o que vulnere los derechos de
          otras personas.
        </p>

        <h2>12. Reclamaciones, incidentes y seguridad</h2>
        <p>
          Los usuarios podrán informar sobre problemas relacionados
          con servicios, pagos, comportamiento de otros usuarios
          o posibles irregularidades.
        </p>
        <p>
          ServiHome podrá revisar los reportes y adoptar medidas
          dentro de las funcionalidades disponibles, como solicitar
          información adicional, emitir advertencias o restringir
          cuentas cuando exista una razón justificada.
        </p>
        <p>
          Los usuarios podrán acudir a las autoridades competentes
          cuando consideren que sus derechos han sido vulnerados.
        </p>

        <h2>13. Responsabilidades de las partes</h2>

        <h3>13.1. Profesionales</h3>
        <p>
          Son responsables de ejecutar los servicios que acepten,
          cumplir los acuerdos con los clientes y actuar conforme
          a las normas aplicables a su actividad.
        </p>

        <h3>13.2. Clientes</h3>
        <p>
          Son responsables de proporcionar información correcta,
          cumplir los acuerdos de contratación y realizar los pagos
          correspondientes.
        </p>

        <h3>13.3. ServiHome</h3>
        <p>
          Tiene como propósito mantener disponible la plataforma,
          facilitar la conexión, gestionar solicitudes y ofrecer
          mecanismos para el seguimiento de las operaciones.
        </p>
        <p>
          Estas condiciones no pretenden excluir responsabilidades
          que legalmente correspondan a ServiHome ni limitar los
          derechos irrenunciables de los consumidores.
        </p>

        <h2>14. Privacidad y tratamiento de datos</h2>
        <p>
          ServiHome podrá recopilar y tratar información personal
          necesaria para el registro, autenticación, funcionamiento
          de las cuentas, gestión de solicitudes, pagos y demás
          funcionalidades de la plataforma.
        </p>
        <p>
          El tratamiento deberá realizarse conforme a la legislación
          colombiana sobre protección de datos personales, especialmente
          la Ley 1581 de 2012 y sus normas reglamentarias. Las condiciones
          detalladas se desarrollan en la política de tratamiento
          de datos personales.
        </p>

        <h2>15. Suspensión y terminación de cuentas</h2>
        <p>
          ServiHome podrá contemplar medidas de advertencia, restricción
          o suspensión de cuentas cuando existan indicios de información
          falsa, fraude, incumplimiento de las condiciones de uso,
          conductas que afecten la seguridad de otros usuarios o
          utilización de la plataforma para actividades ilegales.
        </p>
        <p>
          Las medidas deberán aplicarse de manera razonable y los
          usuarios podrán solicitar la revisión de las decisiones
          mediante los canales de atención establecidos.
        </p>

        <h2>16. Propiedad intelectual</h2>
        <p>
          Los elementos propios de ServiHome, incluyendo su nombre,
          identidad visual, diseño, código fuente y contenidos originales,
          estarán sujetos a los derechos de propiedad intelectual
          que correspondan.
        </p>
        <p>
          Los usuarios conservarán los derechos que les correspondan
          sobre el contenido que publiquen, sin perjuicio de las
          autorizaciones necesarias para mostrarlo y utilizarlo
          dentro de la plataforma.
        </p>

        <h2>17. Modificaciones de los términos</h2>
        <p>
          Estos términos podrán actualizarse cuando existan cambios
          en las funcionalidades, el modelo de negocio, los procedimientos
          o las condiciones legales aplicables.
        </p>
        <p>
          Las modificaciones deberán comunicarse mediante los mecanismos
          que se establezcan y, cuando corresponda, se solicitará
          nuevamente la aceptación de las condiciones actualizadas.
        </p>

        <h2>18. Legislación aplicable</h2>
        <p>
          Como proyecto desarrollado en Colombia, ServiHome toma
          como referencia la legislación colombiana aplicable,
          incluyendo:
        </p>
        <ul>
          <li>Ley 1581 de 2012, sobre protección de datos personales.</li>
          <li>Ley 527 de 1999, sobre mensajes de datos y comercio electrónico.</li>
          <li>Ley 1480 de 2011, Estatuto del Consumidor.</li>
          <li>Ley 2439 de 2024, relacionada con la protección de consumidores en el comercio electrónico.</li>
        </ul>
        <p>
          También se tendrán en cuenta las demás normas que resulten
          aplicables según el funcionamiento definitivo de la plataforma.
        </p>

        <h2>19. Contacto y atención al usuario</h2>
        <p>
          ServiHome contempla habilitar canales de comunicación para
          que los usuarios puedan realizar consultas, presentar
          reclamaciones, reportar incidentes y solicitar información
          relacionada con sus cuentas y servicios.
        </p>
        <p>
          Los datos de contacto oficiales se incorporarán cuando
          el proyecto defina sus canales institucionales.
        </p>

        {mostrarVolver && (
          <div className="legal-volver">
            <Link to="/">Volver al inicio</Link>
          </div>
        )}
      </div>
    </section>
  );
}

export default Terminos;
