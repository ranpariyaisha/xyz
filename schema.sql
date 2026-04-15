CREATE DATABASE health_record_db;
GO

USE health_record_db;
GO

CREATE TABLE users (
    id INT IDENTITY(1,1) PRIMARY KEY,
    name NVARCHAR(100) NOT NULL,
    email NVARCHAR(100) UNIQUE NOT NULL,
    password NVARCHAR(255) NOT NULL
);
GO

CREATE TABLE patients (
    id INT IDENTITY(1,1) PRIMARY KEY,
    user_id INT NOT NULL,
    name NVARCHAR(100) NOT NULL,
    age INT NOT NULL,
    gender NVARCHAR(20) NOT NULL,
    is_completed BIT DEFAULT 0 NOT NULL,
    CONSTRAINT FK_Patients_Users FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
GO

CREATE TABLE records (
    id INT IDENTITY(1,1) PRIMARY KEY,
    patient_id INT NOT NULL,
    symptoms NVARCHAR(MAX) NOT NULL,
    diagnosis NVARCHAR(255),
    date DATE NOT NULL,
    CONSTRAINT FK_Records_Patients FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE
);
GO
