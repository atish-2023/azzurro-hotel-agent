# Azzurro Hotel Agent

A Python-based hotel operations automation agent that interacts with the Azzurro Hotels REST API to manage guest arrivals, room assignments, housekeeping, maintenance requests, guest messages, and safety notices.

## Overview

The agent continuously monitors hotel events, processes operational tasks, makes room allocation decisions, and sends updates through API requests. It uses predefined rules and automated workflows to handle daily hotel operations.

## Features

- **Guest Check-in:** Detects guest arrival events and manages pending room assignments.
- **Smart Room Allocation:** Selects rooms based on capacity, cleanliness, availability, floor restrictions, and guest preferences.
- **Guest Communication:** Classifies incoming messages and sends predefined responses.
- **Safety Management:** Processes safety notices, blocks restricted rooms, and relocates affected guests before deadlines.
- **Housekeeping:** Identifies rooms requiring cleaning and submits cleaning requests based on priority.
- **Maintenance Management:** Detects room-related problems and dispatches repair requests.
- **Event Monitoring:** Continuously fetches and processes new hotel events.
- **Error Handling:** Handles API failures, retries pending operations, and prevents individual errors from stopping the agent.

## Technology Stack

- **Python** – Core programming language
- **Requests** – REST API communication and HTTP sessions
- **Regular Expressions (re)** – Message classification and time extraction
- **OS** – Environment variable handling
- **Time** – API request throttling and scheduling
- **REST API** – Communication with the hotel management system

## How It Works

The agent follows a continuous event-driven workflow:

1. **API Connection:** Connects to the hotel API using Bearer Token authentication and checks the system status.
2. **Data Fetching:** Retrieves booking information and maintains a local booking cache.
3. **Event Monitoring:** Fetches new events using a cursor-based polling mechanism and tracks processed event IDs to avoid duplicate handling.
4. **Guest Management:** Detects guest arrivals, checks room availability, selects suitable rooms, and submits assignment requests.
5. **Message Processing:** Identifies guest message topics using regular expressions and sends appropriate predefined replies.
6. **Safety Handling:** Reads safety notices, identifies restricted rooms, relocates affected guests, and verifies room readiness.
7. **Housekeeping:** Prioritizes available rooms for cleaning and submits cleaning requests.
8. **Maintenance:** Detects maintenance requirements and dispatches repair requests.
9. **Continuous Monitoring:** Refreshes room and booking information, handles completed tasks, and continues until the assessment is finished.

## Project Structure

```text
azzurro-hotel-agent/
│
├── hotel_agent.py    # Main automation agent
├── .gitignore        # Excludes unnecessary and sensitive files
└── README.md         # Project documentation
```

## Installation and Setup

**1. Clone the repository**

```bash
git clone https://github.com/atish-2023/azzurro-hotel-agent.git
cd azzurro-hotel-agent
```

**2. Create a virtual environment**

```bash
python -m venv venv
```

**3. Activate the virtual environment**

Windows PowerShell:

```powershell
venv\Scripts\activate
```

**4. Install dependencies**

```bash
pip install requests
```

**5. Configure the API key**

Set your API key as an environment variable.

Windows PowerShell:

```powershell
$env:HOTEL_API_KEY="your_api_key"
```

**6. Run the application**

```bash
python hotel_agent.py
```

## API Operations

The agent communicates with the hotel REST API using the following endpoints:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/status` | Check hotel and assessment status |
| GET | `/bookings` | Retrieve booking information |
| GET | `/rooms` | Retrieve room availability and status |
| GET | `/events` | Fetch new hotel events |
| POST | `/assign` | Assign a room to a booking |
| POST | `/reply` | Send a guest message response |
| POST | `/clean` | Submit a room cleaning request |
| POST | `/repair` | Dispatch a maintenance request |

**API Base URL:** `https://ai-interview.azzurrohotels.com:3007/api/hotel/v1`

## Error Handling and Reliability

- Uses a shared API session with Bearer Token authentication.
- Limits API requests to approximately four requests per second.
- Uses a 15-second request timeout.
- Handles API and processing errors without stopping the entire agent.
- Tracks processed events to avoid duplicate processing.
- Retries pending room assignments and guest responses.
