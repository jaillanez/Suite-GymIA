/**
 * Pregunta de confirmación para cancelar un turno: avisa antes si la clase se pierde.
 * @param {import('../contracts/types.js').ScheduleEntry} schedule
 */
export function cancelBookingQuestion(schedule) {
  const when = new Date(schedule.date).toLocaleString("es-AR", {
    weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit", hour12: false,
  });
  const name = `${schedule.class_type}, ${when}`;
  if (schedule.status === "waitlist") return `¿Salir de la lista de espera de ${name}?`;
  return schedule.refund_on_cancel
    ? `¿Cancelar ${name}?\n\nEstás a tiempo: no perdés la clase.`
    : `¿Cancelar ${name}?\n\nYa pasó el límite para cancelar sin cargo: vas a PERDER la clase.`;
}
