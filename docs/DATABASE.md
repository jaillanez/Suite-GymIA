# Base de Datos - GymIA

## Esquema de Tablas

### users
```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(120) UNIQUE NOT NULL,
    password VARCHAR(255) NOT NULL,
    name VARCHAR(100),
    last_name VARCHAR(100),
    avatar_initials VARCHAR(2),
    plan VARCHAR(50) DEFAULT 'mensual',
    plan_status VARCHAR(20) DEFAULT 'active',
    plan_end_date DATE,
    membership_start DATE,
    current_weight FLOAT,
    target_weight FLOAT,
    height FLOAT,
    role VARCHAR(20) DEFAULT 'cliente',  -- admin, cliente
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### gym_settings
```sql
CREATE TABLE gym_settings (
    id SERIAL PRIMARY KEY,
    gym_name VARCHAR(100) DEFAULT 'Mi Gimnasio',
    gym_subdomain VARCHAR(50) UNIQUE,
    address VARCHAR(255),
    phone VARCHAR(50),
    email VARCHAR(120),
    logo_url VARCHAR(500),
    primary_color VARCHAR(7) DEFAULT '#1a5f66',
    secondary_color VARCHAR(7) DEFAULT '#e68a00',
    admin_id INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### routines
```sql
CREATE TABLE routines (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    name VARCHAR(100) NOT NULL,
    muscle_group VARCHAR(50),
    exercises JSONB,  -- [{"name": "Sentadilla", "sets": 4, "reps": 12}]
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### workout_logs
```sql
CREATE TABLE workout_logs (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    routine_id INTEGER REFERENCES routines(id),
    date DATE,
    duration_minutes INTEGER,
    calories_burned INTEGER,
    exercises_completed JSONB,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### progress
```sql
CREATE TABLE progress (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    date DATE,
    weight FLOAT,
    body_fat FLOAT,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### schedules
```sql
CREATE TABLE schedules (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    class_type VARCHAR(50),
    instructor VARCHAR(100),
    date TIMESTAMP,
    spots INTEGER DEFAULT 20,
    booked INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### invoices
```sql
CREATE TABLE invoices (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    amount DECIMAL(10,2),
    status VARCHAR(20) DEFAULT 'pending',
    mp_preference_id VARCHAR(100),
    mp_payment_id VARCHAR(100),
    plan VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### access_logs
```sql
CREATE TABLE access_logs (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    access_type VARCHAR(20),  -- entry, exit
    qr_code VARCHAR(100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

## Índices
```sql
CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_role ON users(role);
CREATE INDEX idx_gym_settings_admin ON gym_settings(admin_id);
CREATE INDEX idx_routines_user ON routines(user_id);
CREATE INDEX idx_workout_logs_user ON workout_logs(user_id);
CREATE INDEX idx_progress_user ON progress(user_id);
CREATE INDEX idx_schedules_user ON schedules(user_id);
CREATE INDEX idx_invoices_user ON invoices(user_id);
```

## Relaciones

```
users (1) ----< (N) gym_settings
users (1) ----< (N) routines
users (1) ----< (N) workout_logs
users (1) ----< (N) progress
users (1) ----< (N) schedules
users (1) ----< (N) invoices
users (1) ----< (N) access_logs
```

## Consultas Útiles

### Ver usuarios por gimnasio
```sql
SELECT u.*, gs.gym_name 
FROM users u 
JOIN gym_settings gs ON u.id = gs.admin_id
WHERE u.role = 'admin';
```

### Estadísticas de usuario
```sql
SELECT 
    COUNT(*) as total_workouts,
    SUM(calories_burned) as total_calories,
    AVG(duration_minutes) as avg_duration
FROM workout_logs
WHERE user_id = 1;
```

### Progreso de peso
```sql
SELECT date, weight 
FROM progress 
WHERE user_id = 1 
ORDER BY date DESC;
```
