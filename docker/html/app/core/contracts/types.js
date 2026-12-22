/**
 * @typedef {'cliente'|'admin'|'recepcion'} UserRole
 */

/**
 * @typedef {{
 *   id?: number,
 *   name: string,
 *   email: string,
 *   role: UserRole,
 *   avatar_initials?: string,
 *   plan?: string,
 *   plan_status?: 'active'|'inactive'|string,
 *   membership_start?: string,
 *   plan_end_date?: string,
 *   last_name?: string,
 *   current_weight?: number|null,
 *   target_weight?: number|null,
 *   height?: number|null,
 *   branch_id?: number|null
 * }} UserProfile
 */

/**
 * @typedef {{
 *   success?: boolean,
 *   error?: string,
 *   message?: string
 * }} ApiBaseResponse
 */

/**
 * @typedef {{
 *   date: string,
 *   weight?: number
 * }} ProgressEntry
 */

/**
 * @typedef {{
 *   class_type: string,
 *   date: string,
 *   instructor?: string,
 *   room?: string,
 *   status: string,
 *   segment?: 'upcoming'|'history',
 *   session_id?: number,
 *   refund_on_cancel?: boolean
 * }} ScheduleEntry
 */

/**
 * @typedef {{
 *   name: string,
 *   muscle_group?: string,
 *   exercises?: Array<unknown>
 * }} RoutineEntry
 */

/**
 * @typedef {{
 *   id?: number,
 *   invoice_number?: string,
 *   date: string,
 *   description?: string,
 *   amount: number,
 *   status: 'paid'|'pending'|string
 * }} InvoiceEntry
 */

/**
 * @typedef {{
 *   gym_name?: string,
 *   gym_subdomain?: string,
 *   logo_url?: string,
 *   address?: string,
 *   phone?: string,
 *   email?: string,
 *   primary_color?: string,
 *   secondary_color?: string
 * }} GymSettings
 */

/**
 * @typedef {'dashboard'|'gymia'|'rutinas'|'progreso'|'turnos'|'facturacion'|'acceso'|'perfil'|'admin-dashboard'|'admin-users'|'admin-bookings'|'admin-cash'|'admin-assistant'|'admin-reminders'|'admin-drift'|'admin-birthdays'|'admin-instructors'|'admin-staff'|'admin-memberships'|'admin-invoices'|'admin-schedules'|'admin-gym-config'} AppPageId
 */

export {};
