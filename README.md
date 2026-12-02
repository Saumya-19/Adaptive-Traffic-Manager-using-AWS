# Adaptive Traffic Manager using AWS

An AWS-based adaptive traffic management system that monitors website performance, detects traffic surges and server failures, and dynamically manages cloud resources.

## 📌 Overview

Adaptive Traffic Manager uses a Python-based decision engine to analyse website traffic and infrastructure metrics. It calculates a weighted pressure score to identify system conditions and selects appropriate actions such as auto-scaling, server replacement and IP-based rate limiting.

An interactive dashboard provides live monitoring of traffic, server health, pressure levels and system actions.

## ✨ Key Features

- Real-time traffic and infrastructure monitoring.
- Weighted pressure score calculation.
- Four system states: NORMAL, ELEVATED, HIGH and CRITICAL.
- AWS EC2 auto-scaling (scale-out and scale-in).
- IP-based rate limiting.
- Unhealthy server detection and replacement.
- Interactive dashboard with charts and action logs.
- Cooldown, capacity limits and dry-run support.

## 🛠️ Tech Stack

| Category | Technologies |
|---|---|
| Backend | Python, Flask, Boto3 |
| Frontend | HTML, CSS, JavaScript |
| Visualization | Chart.js |
| Cloud | AWS EC2, ALB, Auto Scaling, CloudWatch |
| Testing | Python Threading, Traffic Simulation |

## ⚙️ How It Works

1. Python traffic generator simulates multiple website visitors.
2. AWS Load Balancer distributes incoming requests across EC2 instances.
3. CloudWatch and application-level monitoring collect performance metrics.
4. Backend calculates the pressure score and diagnoses the system condition.
5. Decision engine selects the appropriate action.
6. Boto3 communicates with AWS to execute supported operations.
7. Dashboard displays live metrics and action history.

## 📊 Live Demo Results

During our live AWS traffic-surge demonstration:

| Metric | Observed Value |
|---|---:|
| Pressure Score | 0.84 |
| System Status | HIGH |
| Requests/Second | 39.4 |
| CPU Utilisation | 81.5% |
| Response Time | 1002 ms |
| Desired Capacity | 2 → 4 |

The system detected a genuine traffic surge and requested an increase in desired EC2 capacity from 2 to 4 instances.

## 🖥️ Dashboard Preview

### 1. Normal Traffic Monitoring
<img width="938" height="471" alt="Screenshot 2026-11-25 201253" src="https://github.com/user-attachments/assets/2987d77d-0026-41f9-bfc1-145a8284136e" />


### 2. High Traffic Scenario
<img width="934" height="431" alt="Screenshot 2026-11-25 201504" src="https://github.com/user-attachments/assets/94991ece-41f4-496d-987c-33d83500882b" />


### 3. Server Monitoring and Scaling
<img width="948" height="368" alt="Screenshot 2026-11-25 202553" src="https://github.com/user-attachments/assets/adfb4e79-8b20-461e-b4b3-f079a1e201ae" />


### 4. Action Logs and Pressure Analysis
<img width="956" height="281" alt="Screenshot 2026-11-25 202106" src="https://github.com/user-attachments/assets/e7dff5f1-2998-424a-9bc1-8739a51c8ae8" />


## 🧪 Testing Scenarios

- Normal traffic conditions
- Genuine traffic surge
- Excessive requests from a single IP
- Server failure
- Server overload

## 🔮 Future Scope

- Machine-learning-based traffic prediction.
- Advanced DDoS protection integration.
- Multi-region cloud deployment.
- Improved cost optimisation and performance analytics.


**Adaptive Traffic Manager – Making Cloud Infrastructure More Adaptive, Automated and Efficient.**
