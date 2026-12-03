Spark Watch — Complete final evaluation preparation
I've reopened and inspected your actual SparkWatch_Deployment_Ready.zip, including the backend, frontend templates, security implementation, database models, machine learning algorithms and evaluation reports.

I also attempted to access your deployed Spark Watch website, but the website could not be retrieved from my browsing environment. Therefore, the technical explanations below are based on your actual corrected source code rather than assumptions about the live website.

Since you have primarily vibe-coded this project, I'll explain everything from the fundamentals, including what the technologies do, why you used them, how the features work internally and what you should say during your evaluation.
1. Understand your project in one minute
Project name: Spark Watch

Domain: Intelligent resource management, sustainability, facility management and predictive analytics.

Target users: Residential societies, educational campuses, offices and commercial properties.
Problem statement
Most communities manage electricity and water consumption reactively. They discover excessive usage, possible leakage and resource wastage only after receiving utility bills or complaints.

Traditional monitoring systems may display consumption, but they do not necessarily predict future demand or help administrators manage the underlying operational problems.
Your solution
Spark Watch brings resource monitoring, machine learning, financial analysis, maintenance management and community participation into a single platform.
Collect
Receive electricity and water consumption data.
Analyse
Understand historical usage patterns.
Predict
Forecast consumption for the next 30 days.
Detect
Identify abnormal consumption and possible leakage.
Act
Assign maintenance and address complaints.
Verify
Compare resource usage before and after repairs.
Improve
Reduce resource wastage and estimated expenditure.
This is known as a closed-loop resource management system. Your project doesn't stop at identifying a problem; it provides mechanisms to take action and measure subsequent improvement.
Opening speech for your evaluation
Good morning. Our project, Spark Watch, is an intelligent resource management and operational sustainability platform designed for residential societies, campuses and commercial properties.

The problem we aim to solve is the reactive nature of traditional electricity and water management, where resource wastage is often discovered only after receiving high utility bills.

Spark Watch integrates real-time monitoring, adaptive machine learning, anomaly detection, financial estimation, maintenance management and resident complaint tracking into one unified platform.

Our system supports both simulated and actual meter data through authenticated APIs, making it adaptable to different organisations and their infrastructure.

We have developed and deployed the application using Python, FastAPI, HTML, CSS, JavaScript and PostgreSQL.

2. Complete technology stack
This is something you must know because judges frequently ask why particular technologies were selected.
Technology	Purpose in Spark Watch
HTML5	Structure of web pages
CSS3	Styling, responsive layouts, dark and light themes
JavaScript	Interactivity, API requests and dynamic charts
Jinja2	Reusable HTML templates rendered by Python
SVG	Native data visualisation and charts
Python	Backend, business logic and machine learning
FastAPI	Web server framework and REST API development
Uvicorn	Runs the FastAPI ASGI application
Pydantic	API input validation
SQLAlchemy 2	Interaction between Python and the relational database
PostgreSQL	Hosted persistent database
SQLite	Local development and testing database
Psycopg	Python's PostgreSQL database driver
Alembic	Database schema migrations
NumPy	Numerical and statistical calculations
Scikit-learn	Anomaly detection and forecasting algorithms
WebSockets	Real-time meter reading delivery
scrypt	Secure password hashing
SHA-256	Hashing session tokens
Pytest	Automated testing
HTTPX	API testing
Git and GitHub	Version control and source repository
Render	Cloud application and database hosting
Docker	Containerisation configuration
Important: Your exported repository contains some React, TypeScript and Vite scaffold files from Google AI Studio. However, your corrected application's actual hosted runtime is Python FastAPI with Jinja2, HTML, CSS and vanilla JavaScript. Do not describe React or Node.js as your main application architecture.
3. Understand the complete architecture
Your project follows a three-layer architecture implemented as a modular monolith.

A modular monolith means that the application is divided into independent modules internally, but all those modules run within one application server. We have not used separately deployed microservices.
How does the frontend communicate with the backend?
Imagine a resident submits a water leakage complaint.
1. The resident fills in an HTML form.
2. JavaScript collects the form data.
3. JavaScript sends a POST request to the FastAPI endpoint /api/complaints.
4. FastAPI uses Pydantic to validate the request.
5. The authentication module verifies the user's session and permissions.
6. SQLAlchemy inserts the complaint into PostgreSQL.
7. FastAPI returns a JSON response.
8. JavaScript updates the interface with the saved complaint.
This is a complete full-stack workflow.
What is an API?
An API is an interface through which two software components communicate.

In your project, the frontend communicates with the Python backend using HTTP requests.
HTTP method	Meaning	Example in your project
GET	Retrieve information	View meter readings
POST	Create data or trigger an operation	Submit a complaint
PATCH	Partially update information	Change complaint status
What is REST?
REST is an architectural style for designing APIs around resources, HTTP methods and standard request-response behaviour.

Some actual API endpoints in your application:
Endpoint	Function
POST /api/auth/login	Authenticate users
GET /api/auth/me	Retrieve logged-in user
GET /api/community	Get property hierarchy
GET /api/meters	Retrieve authorised meters
POST /api/readings	Add meter readings
POST /api/readings/import	Import CSV records
GET /api/forecast	Generate society forecast
POST /api/forecast/custom	Analyse custom dataset
POST /api/alerts/scan	Detect anomalies
GET /api/billing	Calculate estimated costs
POST /api/complaints	Submit complaint
GET /api/operations/status	Retrieve operational status
GET /api/reports.csv	Download report
GET /api/health	Check database readiness
FastAPI also generates OpenAPI documentation. You can show your judges the following page to demonstrate the backend API structure:

https://spark-watch.onrender.com/docs
4. Important technologies explained
FastAPI
FastAPI is a Python framework used for developing web applications and APIs.

You selected it because it provides automatic request validation, API documentation, WebSocket support and convenient integration with Python ML libraries.

Why FastAPI instead of Django or Flask?

FastAPI provides a relatively lightweight, API-oriented architecture with built-in type-based validation and automatic documentation. It suits a data-intensive application such as Spark Watch.

Django and Flask could also have been used, but FastAPI fits the selected architecture well.
Uvicorn
FastAPI defines your application logic. Uvicorn runs that application as a web server.

For example:
uvicorn app.main:app --port 8000
Here, app.main identifies your Python module and the final app identifies the FastAPI application object.

Uvicorn is an ASGI server, which supports asynchronous communication, including WebSockets.
Jinja2
Jinja2 is a Python templating engine that generates HTML dynamically.

Instead of repeating the sidebar, header and navigation in every HTML file, your application uses a reusable base.html template.

Other pages inherit its structure, which improves consistency and maintainability.
SQLAlchemy
SQLAlchemy is an ORM (Object Relational Mapper).

Normally, to retrieve records from a SQL database, we write SQL queries. SQLAlchemy allows us to represent database tables as Python classes and work with them using Python expressions.

For example, conceptually:
select(User).where(User.email == email)
SQLAlchemy translates this expression into the appropriate database query.

It also allows the application to support SQLite locally and PostgreSQL on Render without rewriting the entire database layer.
Alembic
Alembic manages changes to the database schema.

Suppose your original application had no complaint functionality. After adding complaint tables, deleting the existing database would also delete existing user accounts and readings.

Alembic allows us to apply version-controlled schema changes while retaining existing records.

Your project contains three database migration revisions.
Pydantic
Pydantic validates incoming information.

For instance, a meter reading must contain a valid timestamp, meter identifier and numerical consumption value.

Pydantic helps reject incorrectly structured input before it reaches the business logic. Further application-specific validation and database constraints enforce rules such as nonnegative consumption and authorised meter access.
NumPy and Scikit-learn
NumPy performs numerical operations such as calculating averages, medians, deviations and prediction errors.

Scikit-learn provides the machine learning algorithms used by your application:
- Isolation Forest for anomaly detection.
- Random Forest Regressor for forecasting.
Both algorithms execute directly in Python. Your core application does not require any Gemini or other external AI API.
5. Database architecture
Your hosted application uses PostgreSQL, a relational SQL database.
Why PostgreSQL instead of MongoDB?
Spark Watch contains highly structured, interconnected information.

A community contains buildings. Buildings contain floors. Floors contain units. Units contain meters. Meters contain consumption records.

A relational database is a natural fit because it provides foreign keys, constraints, relationships, transactions and structured queries.

MongoDB could also model this information, but PostgreSQL makes enforcing relational integrity particularly straightforward.
Database relationships
Your actual application has 18 database tables.
Table/entity	Stores
Community	Society or campus information
Building	Buildings within communities
Floor	Building floors
Unit	Apartments or monitored spaces
Meter	Electricity and water meters
Reading	Historical resource consumption
User	User account and role information
UserSession	Authentication sessions
Threshold	Consumption alert limits
Alert	Detected abnormal events
Goal	Sustainability targets
Tariff	Electricity and water rates
WorkspaceMode	Real or simulated workspace classification
DeviceKey	Meter gateway credentials
WorkOrder	Maintenance jobs
OperationsAudit	Operational action history
Complaint	Resident-submitted issues
ComplaintEvent	Complaint activity and status history
Important database concepts used
Primary key: Uniquely identifies a record.

Foreign key: Links a record to another table. For example, a reading contains a meter ID that refers to an existing meter.

Unique constraint: Prevents unwanted duplicate records. Your application prevents two readings from sharing the same meter and timestamp.

Transaction: Groups database operations into a single consistent unit. For example, if a CSV batch contains invalid information, it should not partially insert records without warning.

Persistence: Information remains stored after the application server restarts.

This is why your complaints, accounts and consumption records can remain available after a Render redeployment.
6. Security — very important for your evaluation
Your mentor specifically asked about password hashing, authentication and authorisation. Make sure you understand the difference between these three concepts.
Concept	Meaning
Authentication	Verifies who the user is
Authorisation	Determines what the user is allowed to do
Password hashing	Protects stored passwords from being directly readable
A. Password hashing
Your project uses scrypt, a password-based key derivation function designed to make password guessing computationally expensive.

The original password is never stored directly in the database.
User enters password
Password
+
Random salt
scrypt hashing
Computationally expensive derivation
Database stores derived hash, salt and parameters
Your actual configuration:
Parameter	Value
Algorithm	scrypt
Salt size	16 bytes
N	16,384
r	8
p	1
Derived hash length	32 bytes
Minimum password length	12 characters
What is a salt?
A salt is randomly generated data added to the password hashing process.

Even when two users choose the same password, their stored hashes should differ because their salts are different.
Hashing vs encryption
Encryption is reversible with an appropriate key.

Password hashing is designed to be one-way. During login, the application hashes the submitted password using the stored salt and compares the result with the stored hash.

Your project uses constant-time comparison through Python's hmac.compare_digest when checking password hashes.

Why scrypt instead of SHA-256 for passwords?

SHA-256 is intentionally fast. Password hashing should be computationally expensive to reduce the effectiveness of brute-force guessing. scrypt also imposes memory costs.

Your project uses SHA-256 for high-entropy session tokens and device keys, not for user passwords.
B. Authentication
Your project does not use JWT authentication. It uses opaque, revocable bearer session tokens.

This is an important distinction.
How it works:
1. User submits email and password.
2. Backend verifies the password.
3. Backend generates a cryptographically random session token.
4. The token's SHA-256 hash is stored in the database.
5. Browser receives the original session token.
6. Subsequent API requests include that token in the Authorization header.
7. Backend verifies the token, expiry and user permissions.
Your sessions expire after 8 hours.

Logging out revokes the session in the database. This is one advantage of server-side sessions: the server can immediately invalidate a token.
C. Authorisation — RBAC
RBAC stands for Role-Based Access Control.

Your application has three principal roles.
Capability	Admin	Manager	Resident
Community-wide monitoring	Yes	No	No
Assigned building access	Yes	Yes	Own unit only
Add meter readings	Yes	Yes	No
Configure assets	Yes	No	No
Configure tariffs and limits	Yes	No	No
Manage maintenance	Yes	Yes	No
Submit complaints	Yes	Yes	Yes
Manage complaint status	Yes	Yes	No
View authorised forecasts	Yes	Yes	Yes
Provision users	Yes	No	No
The backend also implements tenant isolation.

A tenant is an independent organisation or society using the platform. Users belonging to one community must not be able to retrieve another community's data.
Additional security features
Your source code includes hashed device credentials, input validation, session revocation, WebSocket origin validation, content security policy headers, disabled iframe embedding for hosted deployment and protection against certain CSV injection attacks.

Do not claim complete production-grade security. Your current application still stores bearer tokens in browser sessionStorage, and additional protection such as login throttling and hardened cookie-based authentication remains future work.
7. Explanation of every UI tab
You do not need to memorise the entire source code. For each tab, remember its purpose, how it works internally and one practical example.
7.1 Overview — Central dashboard
Overview
The Overview tab provides a consolidated view of electricity usage, water usage, estimated expenditure, carbon footprint, alerts, sustainability goals and community complaint counts.
Illustrative dashboard valuesElectricity usage12,480 kWh
Water usage84,650 L
Estimated expenditure₹98,420
Active alerts4
1K kWh1.2K kWh1.5K kWh1.8K kWh2K kWhMonTueWedThuFriSatSun
How it works internally: FastAPI retrieves authorised readings from PostgreSQL, aggregates them by period and resource type, calculates financial and environmental metrics, and sends the results to the frontend. JavaScript renders the values and SVG charts.

What to demonstrate: Change the building or time-period filter and show how consumption analytics respond.

What to tell the judges:
Our dashboard acts as a central resource command centre. It transforms raw meter readings into understandable operational metrics, helping administrators quickly identify consumption trends, excessive expenditure and issues requiring attention.

Not every dashboard section follows the same date filter; alert and complaint summaries have their own operational scope.
7.2 Analytics & Forecasting — Adaptive ML engine
Analytics & Forecasting
This is one of your strongest technical features.

Your forecasting system predicts electricity and water consumption for the next 30 days using historical data.

It provides two modes:
Mode	Function
Society forecast	Uses readings already stored for the authorised community or selected property
Custom dataset forecast	Uses an independently uploaded CSV dataset
The second mode is particularly valuable because the platform is not restricted to one predefined society.
What makes it adaptive?
Different societies have different consumption behaviours.

For example, a residential society may experience higher electricity demand during evenings, while an office may experience greater consumption during working hours.

Spark Watch fits its forecasting models using the selected historical dataset rather than returning predictions from one universal, fixed model.
Forecasting pipeline
Historical data
Society readings or uploaded CSV
Preprocessing
Validate values, dates and measurement units
Daily aggregation
Exclude incomplete historical days
Feature engineering
Extract calendar and seasonal patterns
Chronological model evaluation
Compare weekday baseline and Random Forest
Model selection and refitting
Select the model with lower validation MAE
30-day predictions
Forecast values, metrics and uncertainty bands
Custom dataset requirements
Parameter	Supported value
Minimum historical data	14 complete days
Recommended historical data	60–90 days or more
Maximum daily rows	3,660
Maximum hourly rows	150,000
Maximum custom file size	22 MiB
Prediction horizon	30 days
A custom daily CSV can look like:
date,value
2026-11-01,1250.5
2026-11-02,1320.2
2026-11-03,1180.8
The example is only three rows long, so it illustrates the format rather than providing enough history to generate a forecast.

Uploading a custom forecast dataset does not permanently insert its records into your society's database.
What to tell the judges
Our forecasting engine is adaptive. Rather than using one fixed pretrained model, it learns from the historical consumption of each society or independently uploaded dataset. We compare Random Forest regression against a weekday-based statistical baseline and select the better-performing approach using chronological validation.

Demonstration: Upload a custom dataset and show the 30-day prediction, selected model and evaluation metrics.
7.3 Live Monitor — Real-time communication
Live Monitor
This tab displays newly received meter readings without requiring manual page refreshes.

It also provides a simulator for demonstrating electricity spikes and abnormal water consumption.
WebSockets vs HTTP
HTTP	WebSocket
Request-response communication	Persistent two-way connection
Client normally initiates requests	Server can deliver updates
Suitable for retrieving historical reports	Suitable for live meter updates
Your WebSocket endpoint is:
/ws/live
Actual implementation
The backend authenticates the WebSocket connection, initially sends the latest 12 authorised readings and subsequently checks the database for newer records.

Readings are delivered in ascending ID order, in batches of up to 200. The browser uses a cursor and deduplication to support reconnection.

The backend also rechecks the session and user permissions while the stream remains connected.

Technically, the server periodically checks PostgreSQL for new readings and delivers them through WebSockets. It does not use an external event broker such as Kafka or MQTT.
Simulator
The demonstration workspace supports normal consumption, electricity spikes and a three-hour persistent water-flow scenario.

What to tell the judges:
We use authenticated WebSockets to provide near-real-time meter monitoring. The backend detects newly persisted readings and streams them to the browser through a persistent connection. We also provide a controlled simulator to reproduce abnormal consumption scenarios without requiring physical smart-meter hardware during the demonstration.

Demonstration: Generate a water-leak scenario, then navigate to Alert Centre.
7.4 Community Assets — Custom property management
Community Assets
This tab allows administrators to define their organisation's actual physical infrastructure.

For example:
Residential Society
 Building A
 Floor 1
 Apartment 101
 Electricity meter
 Water meter
 Apartment 102
 Floor 2
 Building B
The administrator can add buildings, floors, units and meters. Occupancy information can also be associated with units.

Each entity is persisted in a corresponding relational database table.

What to tell the judges:
Spark Watch is not hardcoded for one campus. Administrators can configure their own property hierarchy using buildings, floors, units and meters. This makes the same application adaptable to residential societies, educational institutions and commercial facilities.

7.5 Meters & Readings — Data collection
Meters & Readings
The platform supports four methods of obtaining data.
Method	Real-world usefulness
Manual entry	Useful when readings are recorded by facility staff
CSV upload	Imports existing historical meter records
Device ingestion API	Enables automated external meter integration
Simulator	Tests the application using synthetic readings
Why provide multiple methods?
Not every residential society has smart meters. Manual entry and CSV imports allow organisations to adopt Spark Watch before investing in automated hardware.
Validation
The application validates consumption values, timestamps, authorised meter IDs, duplicate intervals and file contents.

The ordinary database importer supports up to 5,000 rows per batch and provides a validation preview before import.

This is separate from the much larger custom forecasting CSV upload limit.
Cumulative vs interval readings
A cumulative electricity meter continuously increases its total reading.
Time	Cumulative register	Interval consumption
10 AM	1,200 kWh	—
11 AM	1,215 kWh	15 kWh
12 PM	1,233 kWh	18 kWh
Spark Watch works with interval consumption values. It includes a separate utility to convert cumulative meter exports into hourly interval records.

What to tell the judges:
Our ingestion architecture is hardware-independent. We support manual readings, validated bulk CSV imports and authenticated device APIs. This flexibility makes the platform accessible even to societies without fully automated smart-meter infrastructure.

7.6 Alert Centre — Intelligent anomaly detection
Alert Centre
The Alert Centre identifies unusually high consumption that may indicate resource wastage or equipment problems.

There are two main detection approaches:
Approach	Meaning
Threshold detection	Detects consumption exceeding an administrator-defined limit
Smart anomaly detection	Detects behaviour deviating from historical patterns
Why not use only thresholds?
Imagine a hostel normally consumes 60 kWh during an evening hour but only 10 kWh during a late-night hour.

A reading of 35 kWh could be completely normal in the evening but highly unusual at night.

A fixed threshold would struggle to distinguish these situations.

Your contextual anomaly detector compares readings with historical data from similar times of day and weekday/weekend categories.
Illustrative nighttime electricity anomaly
Expected usageActual usage
0 kWh15 kWh30 kWh45 kWh00:0001:0002:0003:0004:0005:0006:00
Unusual nighttime consumption
Inspect equipment that may have been left running.
Detected conditions
Your smart anomaly engine specifically targets high electricity spikes, abnormal nighttime electricity use, unusually high water usage and possible leakage from sustained abnormal water consumption.

Alerts include actual values, expected values, deviation information, severity and suggested inspection actions.

What to tell the judges:
Our hybrid anomaly detection engine combines robust historical statistics, Isolation Forest and domain-specific rules. It identifies abnormal behaviour relative to a meter's historical usage rather than relying exclusively on fixed thresholds. This makes detection contextual and explainable.

Always describe water alerts as possible leaks requiring inspection, not confirmed physical leakage.
7.7 Bill Simulator — Financial intelligence
Bill Simulator
This module estimates electricity and water costs and allows administrators to simulate the financial impact of reducing consumption.

Your electricity billing engine supports marginal slab-wise tariffs.
What is slab-wise billing?
Different portions of electricity consumption can be charged at different rates.

For example, consider the following illustrative tariff:
Slab	Rate
First 100 kWh	₹4/kWh
Next 100 kWh	₹6/kWh
Above 200 kWh	₹8/kWh
Interactive slab tariff example
Illustrative rates, excluding fixed fees and taxes.Electricity consumption250 kWh
First 100 units
100 kWh × ₹4
₹400
Next 100 units
100 kWh × ₹6
₹600
Remaining units
50 kWh × ₹8
₹400
Estimated bill
₹1,400
What-if consumption reduction20%
Projected bill₹1,000
Estimated savings₹400
The important point is that reducing electricity consumption by 20% does not necessarily reduce the bill by exactly 20%, because the applicable tariff slabs may change.

Your backend recalculates the tariff under the reduced-consumption scenario.

What to tell the judges:
The Bill Simulator converts resource consumption into understandable financial estimates. It supports configurable electricity tariff slabs and water rates, allowing users to evaluate different conservation scenarios before implementing them.

These are estimated bills, not official utility invoices.
7.8 Sustainability — Environmental intelligence
Sustainability
This tab encourages measurable resource conservation.

It includes saving targets, progress tracking, carbon footprint calculations, sustainability ratings and an improvement-based eco leaderboard.
Carbon footprint calculation
Your system estimates electricity-related carbon emissions using:
\[
\text{Carbon emissions}=\text{kWh consumed}\times\text{Emission factor}
\]
For example, using an illustrative emission factor of 0.7 kgCO₂e/kWh:
\[
1000\times0.7=700\text{ kgCO₂e}
\]
The emission factor can be configured. Water consumption is not directly treated as electricity-related carbon emissions.
Eco leaderboard
Instead of rewarding the building with the lowest absolute consumption, your application compares consumption improvements across equivalent historical periods.
Illustrative conservation leaderboard
1
Hostel B
24%
2
Hostel A
18%
3
Academic Block
12%
4
Research Labs
7%
Percentage improvement against historical usage.
Your implementation requires adequate readings for fair period comparisons so missing telemetry does not automatically produce a favourable conservation ranking.

What to tell the judges:
The sustainability module connects resource conservation with measurable targets and environmental impact. Instead of unfairly comparing the absolute consumption of large and small buildings, our leaderboard evaluates improvements against their historical usage.

The current application provides improvement rankings, rather than a complete challenge registration or reward distribution system.
7.9 Reports & Export — Data transparency
Reports & Export
This tab allows authorised users to view and download structured consumption reports.

The exported information can be used for society meetings, utility expenditure reviews, sustainability assessments and independent analysis.

The backend generates CSV files based on the user's permissions and selected reporting scope.

What to tell the judges:
Spark Watch provides data portability rather than locking information inside the dashboard. Authorised users can export consumption records for external analysis, administrative reviews and sustainability reporting.

7.10 Operations Centre — Real-world utility
Operations Centre
This is the most important tab for demonstrating that Spark Watch is more than a college dashboard project.
Function	Purpose
Workspace creation	Configure an independent real-world organisation
Staff management	Create manager and resident accounts
Device registration	Connect external meter gateways
Meter health	Identify stale and missing readings
Work orders	Assign and track maintenance tasks
Repair verification	Compare consumption before and after maintenance
Audit trail	Record significant operational activities
Real vs simulated workspaces
Your application distinguishes between two environments.
Demo workspace

Contains labelled synthetic data and allows abnormal consumption simulation for testing.
Real workspace

Starts without synthetic readings and accepts actual manual, imported or device data.
The backend blocks the simulator from operating in real workspaces.
IoT integration
Physical smart meter
Measures electricity or water
IoT gateway
Collects and formats sensor readings
Authenticated ingestion API
Validates device key and reading
PostgreSQL
Persists resource measurements
Spark Watch
Analytics, monitoring and alerts
Your actual endpoint is:
POST /api/operations/ingest
X-Device-Key: <device_key>
Example request body:
{
  "timestamp": "2026-12-03T10:00:00Z",
  "value": 14.5
}
The device key identifies the registered meter. The backend validates the request before storing the reading.

If an identical reading is submitted again, the ingestion API can acknowledge it without inserting another record. A conflicting reading for the same meter and interval is rejected.

This is an example of idempotency, an important real-world API concept.

The device integration backend exists and has been tested through API requests. Physical meter hardware has not been independently field-tested.
Work orders and repair verification
A detected anomaly can lead to a maintenance work order with priority, assignee, deadline and repair notes.
Maintenance effectiveness
Illustrative before-and-after scenario0 L2.5K L5K L7.5K L10K LBefore repairAfter repair
Observed reduction69%
Daily difference5,800 L
Your actual system compares complete 24-hour windows before and after the work order. If sufficient data is unavailable, it reports that verification cannot yet be completed.

It measures observed improvement, not guaranteed causal savings attributable entirely to the repair.

What to tell the judges:
Our Operations Centre closes the gap between detection and action. Instead of simply generating alerts, Spark Watch allows organisations to initiate maintenance, document repairs and subsequently measure changes in resource consumption. This is what makes the platform operationally useful.

7.11 Community Complaints — Human-driven intelligence
Community Complaints
This tab provides communication between residents, facility managers and administrators.

Automated meters may identify abnormal usage, but residents can observe physical problems that sensors cannot directly identify.

For instance, a resident may notice a dripping tap before its consumption becomes statistically abnormal.
Complaint lifecycle
Residents can submit and track their own complaints, while administrators and facility managers can assign authorised staff, update statuses and add resolution notes.

The complaint and its activity history are stored in separate database tables.

What to tell the judges:
Our complaint management system combines machine intelligence with human intelligence. Residents actively contribute to resource management by reporting issues, while administrators maintain accountability through assignments, progress updates and timestamped resolution histories.

Demonstration: Submit a complaint as a resident, switch to the administrator, mark it as in progress, and return to the resident account to show that the change persists.
8. Machine learning — understand it properly
You should spend the most time studying this section because it is the technically distinctive part of your project.

Your application uses two principal ML algorithms.
Algorithm	ML category	Application
Random Forest Regressor	Supervised learning	Consumption forecasting
Isolation Forest	Unsupervised learning	Anomaly detection
8.1 Supervised vs unsupervised learning
In supervised learning, the model learns using known target values.

For Random Forest, your inputs are calendar features and your target is historical daily consumption.

In unsupervised learning, the algorithm identifies patterns or unusual observations without requiring labelled target values during fitting.

Isolation Forest learns patterns in historical consumption residuals and helps identify unusual observations.
8.2 Random Forest Regressor
A Random Forest is an ensemble of multiple decision trees.

Ensemble learning means combining multiple models to produce a more robust result.
Three representative tree predictions are illustrated. The actual model contains 64 trees.
Each tree produces a numerical prediction. The Random Forest combines the predictions by averaging them.
Actual model configuration
RandomForestRegressor(    n_estimators=64,    max_depth=6,    min_samples_leaf=2,    random_state=42,    n_jobs=1)
Parameter	Meaning
n_estimators=64	Uses 64 decision trees
max_depth=6	Restricts how deep each tree can grow
min_samples_leaf=2	Requires at least two training observations in a leaf
random_state=42	Makes randomized training reproducible
n_jobs=1	Uses one processing job
Limiting tree depth and leaf size helps reduce overfitting.
Why Random Forest?
It can learn nonlinear relationships, works well on many structured datasets, does not require a GPU and is relatively easy to integrate into a Python application.

However, Random Forest is not always the best forecasting model. It also has limitations when extrapolating trends beyond historical conditions.

That is why your application compares it with a simpler baseline.
8.3 Feature engineering
Feature engineering means transforming raw information into useful model inputs.

Your forecasting implementation extracts six calendar-based numerical features.
Feature	Purpose
Day of week	Distinguishes weekday patterns
Sine of weekday	Encodes the weekly cycle
Cosine of weekday	Complements weekly cyclic encoding
Elapsed days	Represents historical time progression
Sine of day of year	Represents annual seasonality
Cosine of day of year	Complements yearly cyclic encoding
Why use sine and cosine?

Monday and Sunday are numerically far apart if represented as 0 and 6, but they are adjacent within the weekly cycle.

Cyclic encoding helps represent that repeating relationship.
Your current model is calendar-aware, not weather-aware. The Mumbai synthetic generator incorporates climatic assumptions, but weather is not currently an input feature of the core forecasting model.

Do not tell the judges that the forecast directly uses live temperature, rainfall or weather APIs.
8.4 Weekday baseline
The weekday baseline predicts future demand using the historical average of comparable weekdays.

For example:
Historical Monday	Electricity
Monday 1	1,200 kWh
Monday 2	1,300 kWh
Monday 3	1,250 kWh
The estimated Monday consumption is:
\[
\frac{1200+1300+1250}{3}=1250\text{ kWh}
\]
Your implementation uses weekday averages from the most recent 56 available historical observations, with a recent-average fallback where necessary.

This approach can outperform Random Forest when consumption is stable and strongly periodic.
8.5 Chronological train-validation-test split
This is an important technical concept.

When predicting future consumption, the model must not learn from future observations before evaluation.
Chronological splitting
Approximately 70% training, 15% validation and 15% testing when sufficient history exists. The implementation adjusts holdout sizes for smaller datasets.
The training set fits the models, the validation set selects the better model, and the test set independently evaluates the selected approach.

The selected model is subsequently refitted on available historical data to generate future predictions.

When history is insufficient for a reliable three-way split, your application uses a simpler baseline with a chronological holdout.

Why not randomly shuffle the data?

Because future observations could leak information into the training process. This would produce artificially optimistic evaluation results.
8.6 Isolation Forest
Isolation Forest detects anomalies by observing how easily an unusual observation can be separated from normal observations.
Normal observation
Usually needs more partitions to isolate.
Anomalous observation
Can often be isolated using fewer partitions.
Your implementation uses:
Parameter	Value
Number of isolation trees	48
Contamination setting	0.025
Random seed	42
Minimum residual history for ML check	80
The contamination parameter represents the assumed outlier proportion used to establish the model's decision threshold. It does not mean that 2.5% of all actual meter readings are guaranteed to be anomalous.
How your anomaly engine actually works
Isolation Forest is only one component of a hybrid detection system.

Your algorithm first compares a new reading with earlier readings from similar times.

It calculates a robust median baseline and Median Absolute Deviation (MAD).
\[
MAD=\operatorname{median}(|x_i-\operatorname{median}(x)|)
\]
The robust deviation score is calculated approximately as:
\[
z=\frac{\text{Observed}-\text{Expected}}{\text{Robust spread}}
\]
The actual spread calculation includes lower bounds to avoid unstable division when variation is small.

The detector uses statistical rules for clear high-side anomalies and consults Isolation Forest for certain borderline cases.
Interactive example
Contextual anomaly calculation
Illustrative baseline of 20 kWh and robust spread of 3 kWh.Observed consumption40 kWh
Robust deviation score6.67
Change from expected100%
High-side statistical anomaly
This demonstrates the statistical component; it does not execute the trained Isolation Forest.
The historical scanner generally requires an uplift of at least 45%, combined with a robust deviation threshold or supporting Isolation Forest classification.

For water, sustained elevated consumption across at least three consecutive hourly intervals can result in a possible-leak classification.

Missing intervals break this continuity instead of being counted as leakage.
What is causal anomaly detection?
In this context, causal means that the detector uses only observations available before the current reading when calculating its historical reference.

It does not mean that the algorithm proves the physical cause of an anomaly.
9. Your actual ML accuracy results
Use the following numbers in tomorrow's evaluation.

I extracted them from trained_models/evaluation.json inside your latest corrected deployment ZIP. These differ from some earlier V3 results because the latest project contains its own evaluation run.
Forecasting evaluation
Mumbai electricity forecast1.24%
WAPE · Random ForestMAE62.36 kWh/day
54 test days
Mumbai water forecast0.96%
WAPE · Weekday baselineMAE812.38 L/day
54 test days
Campus electricity4.88%
WAPE · Random Forest
Campus water5.86%
WAPE · Random Forest
Independent society holdout test
This test is particularly useful because it evaluates the next 30 days against a separate synthetic holdout dataset.
30-day forecasting error comparison
Lower WAPE is betterRandom Forest
3.59%
Weekday baseline
8.63%
Random Forest MAE45.61 kWh
Relative WAPE reduction58.45%
Anomaly detection evaluation
The archived evaluation report records 19,184 evaluated observations and 17 injected anomalous readings.
Synthetic anomaly confusion matrix
Precision100%
Recall100%
F1-score1.00
Archived synthetic evaluation, not real-world sensor performance.
Do not claim that your ML model is 100% accurate in real life. Only 17 anomalous observations were present in this controlled test. Real-world generalisation requires much more extensive evaluation.
Understanding the evaluation metrics
Metric	What it measures
MAE	Average absolute prediction error
RMSE	Prediction error with greater penalty for large mistakes
WAPE	Absolute prediction error relative to total actual consumption
Precision	Proportion of predicted anomalies that were actual anomalies
Recall	Proportion of actual anomalies that were detected
F1-score	Balance between precision and recall
The forecasting formulas are:
\[
MAE=\frac{1}{n}\sum|y_i-\hat y_i|
\]
\[
RMSE=\sqrt{\frac{1}{n}\sum(y_i-\hat y_i)^2}
\]
\[
WAPE=\frac{\sum|y_i-\hat y_i|}{\sum|y_i|}\times100
\]
A WAPE of 3.59% means the total absolute prediction error is approximately 3.59% of the total actual consumption across the evaluated observations.

It is better to report forecasting error directly instead of converting it into an unsupported classification accuracy percentage.
Prediction uncertainty
When sufficient held-out residuals are available, your forecasting module calculates descriptive prediction bands using the 90th percentile of historical absolute errors.
Forecast uncertainty illustration
Historical usageForecast
1.1K1.2K1.3K1.4K1.4KD1D2D3D4D5D6D7D8
Illustrative forecast range. Actual bands require at least 20 held-out residual observations and are not guaranteed statistical confidence intervals.
Best answer when judges ask about accuracy
We evaluated our forecasting engine on multiple chronological synthetic datasets. Our independent 30-day holdout achieved approximately 3.59% WAPE using Random Forest, compared with 8.63% for the weekday baseline. On the synthetic Mumbai dataset, electricity forecasting achieved approximately 1.24% WAPE, while water forecasting achieved 0.96%. We recognise that these are synthetic evaluation results, and real-world deployment requires further field validation.

10. Testing and verification
Your corrected deployment candidate has an archived report documenting 20 passing automated tests.
Testing area	Examples
Authentication	Login, logout, password reset and token revocation
Authorisation	Resident, manager and administrator scope
Password security	Individual random salts and password storage
Data integrity	Duplicate prevention and validated CSV imports
Machine learning	Causal anomaly detection and custom forecasting
Billing	Slab calculations and what-if estimates
Community complaints	Status transitions and resident privacy
Operations	Device ingestion, work orders and repair verification
WebSockets	Authentication, origin validation and cursor delivery
Frontend integration	HTML page routes and static assets
Database	Schema readiness and migration handling
Deployment	PostgreSQL configuration and hosted SQLite rejection
What is Pytest?
Pytest is a Python testing framework that executes automated test functions and checks whether the program behaves as expected.

You can run the tests using:
python -m pytest -q
What is HTTPX?
HTTPX is an HTTP client library. FastAPI's testing tools use it to simulate requests to your application's endpoints.

For example, tests can submit login credentials, obtain a token, create a complaint and verify the resulting response without requiring a person to manually operate the website.
Testing terminology
Unit testing tests individual functions, such as tariff calculation.

Integration testing tests interactions between modules, such as authentication, API requests and database persistence.

End-to-end testing tests complete user workflows through the actual application interface.

Your archived report verifies backend and frontend-route integration tests. Complete browser-based end-to-end testing was not successfully completed in the earlier development environment.
11. Deployment architecture
This is another important part because you have actually deployed the application instead of only demonstrating localhost.

Deployed URL: spark-watch.onrender.com
User's browser
HTTPS requests
Render Web Service
Uvicorn + FastAPI + Python ML
SQLAlchemy / Psycopg
Render PostgreSQL
Persistent application data
GitHub

Automatic deployment
How does Render work?
Render provides cloud infrastructure that executes your application on remote servers.

Your computer is not required to remain switched on.

The project code is stored in GitHub. Render retrieves that source code, installs the dependencies, runs database migrations and launches the application.

Your deployment configuration uses:
Setting	Value
Build command	pip install -r requirements.txt
Start command	python -m scripts.deploy
Health check	/api/health
Database	PostgreSQL
Application runtime	Python
The custom deployment script verifies that PostgreSQL is configured, applies migrations, initializes the demonstration workspace when the database is empty and launches Uvicorn.
What are environment variables?
Environment variables provide configuration values to the application without hardcoding them into the source code.
Variable	Purpose
DATABASE_URL	PostgreSQL connection configuration
SPARK_SETUP_PASSWORD	Private initial demo account password
SPARK_ALLOW_IFRAME	Controls embedding permissions
SPARK_TRUSTED_ORIGINS	Configures trusted WebSocket origins
PORT	Hosting port supplied to the server
Keeping sensitive values outside the Git repository prevents accidental exposure of credentials.
What is CI/CD?
CI means Continuous Integration, where code changes are integrated and checked regularly.

CD means Continuous Delivery or Continuous Deployment, depending on the release process.

Your Render auto-deploy configuration can automatically build and redeploy the application after changes are pushed to the linked GitHub branch.

However, auto-deployment alone does not mean you have a complete CI testing pipeline.

What to tell the judges:
We deployed Spark Watch using Render's cloud infrastructure and a managed PostgreSQL database. The application source is maintained on GitHub, and the deployment supports automatic updates when new commits are pushed. Sensitive configuration is stored using environment variables rather than hardcoded credentials.

12. Understand your folder structure
If judges open VS Code and ask where something is implemented, you should know these locations.
File or directory	Responsibility
app/main.py	FastAPI application, middleware, routes and WebSocket server
app/config.py	Application settings and environment configuration
app/database.py	Database connection and SQLAlchemy sessions
app/models/	Relational database table definitions
app/schemas/	Pydantic input schemas
app/security/	Password hashing, session tokens and RBAC
app/routers/core.py	Authentication, assets, readings and CSV APIs
app/routers/intelligence.py	Analytics, forecasts, alerts, bills and reports
app/routers/custom_forecast.py	Custom dataset forecasting endpoint
app/routers/operations.py	Workspaces, device keys and maintenance APIs
app/routers/complaints.py	Complaint submission and status management
app/services/analytics.py	Billing, analytics, sustainability and verification logic
app/services/monitoring.py	Thresholds, ingestion, simulation and anomaly scanning
app/ml/anomaly_detection.py	Hybrid anomaly detection algorithm
app/ml/forecasting.py	Adaptive forecasting pipeline
app/ml/feature_engineering.py	Calendar and contextual feature calculations
app/ml/training.py	Reproducible synthetic ML evaluation
app/templates/	Jinja2 HTML pages
app/static/css/main.css	Styling and themes
app/static/js/app.js	Frontend interactivity and API integration
migrations/	Database schema revisions
scripts/deploy.py	Hosted application initialization and startup
datasets/	Synthetic and example datasets
trained_models/evaluation.json	Recorded ML evaluation results
tests/	Automated tests
requirements.txt	Python dependencies
Dockerfile	Container deployment configuration
Your ML models are fitted from historical data as needed. The evaluation JSON contains recorded metrics, not serialized pretrained model weights.
13. Your project's unique selling points
These are the main differentiators to emphasise during judging.
Adaptive machine learning
Learns from society-specific historical data and custom CSV datasets instead of depending on a fixed forecasting model.
Closed-loop maintenance
Connects abnormal resource consumption to maintenance actions and subsequent verification.
Hardware-independent adoption
Supports manual, CSV and automated device ingestion, enabling gradual infrastructure upgrades.
Community participation
Residents can report physical issues and monitor progress through a transparent complaint system.
Multi-community architecture
Independent workspaces make the same platform adaptable to multiple organisations.
Financial intelligence
Converts consumption into estimated expenditure and evaluates conservation scenarios.
Secure role-based access
Enforces user permissions and property-level data isolation in the backend.
Your strongest pitch is that Spark Watch combines resource intelligence, operational management and resident participation in one platform.
14. Most probable viva and evaluation questions
25 viva preparation questions
Expand all
1. What problem does your project solve?It addresses reactive electricity and water management by combining consumption monitoring, forecasting, anomaly detection, maintenance workflows and resident complaints.
2. Explain your technology stack.
3. Why did you use FastAPI?
4. Why PostgreSQL instead of MongoDB?
5. Which ML algorithms have you used?
6. Why Random Forest instead of LSTM?
7. Is your forecasting model dynamic?
8. What is your model's accuracy?
9. What is overfitting?
10. How do you avoid data leakage?
11. How do you detect water leakage?
12. What if a meter stops working?
13. How do you secure passwords?
14. Do you use JWT?
15. What is RBAC?
16. How do frontend and backend communicate?
17. Is your application connected to actual smart meters?
18. What if a society has no smart meters?
19. Does the project require AI API keys?
20. How does complaint management work?
21. How do you calculate carbon footprint?
22. How is your project tested?
23. How have you deployed it?
24. Is this production ready?
25. Did you build everything manually?
15. Recommended final evaluation demonstration
Do not just navigate through all the tabs and read their names. Demonstrate a story that shows how the modules work together.
Five-minute demonstration sequence
1. Introduction and problem statement
25s
2. Dashboard and community structure
30s
3. Adaptive forecasting and custom CSV
55s
4. Live simulation and anomaly detection
45s
5. Operations and maintenance
40s
6. Resident complaints and status updates
45s
7. Billing, sustainability and reports
25s
8. Security, architecture and deployment
25s
9. Closing statement
10s
Total time
5 minutes
Since you have two team members, one person can explain the problem, features and real-world utility while the other handles ML, technical architecture and live interaction.

The most impressive sequence would be:

Simulate abnormal water usage → Detect possible leakage → Create a maintenance order → Show repair verification → Demonstrate resident complaint tracking.

Have an existing resolved incident available in case new post-repair verification requires more data than can be collected during the presentation.
16. Future scope
If the judges ask how you would improve the application with additional development time, mention these areas.
Enhancement	Benefit
Physical IoT sensor integration	Automated measurement from actual infrastructure
Weather-aware forecasting	Better modelling of climate-dependent demand
Automated email or mobile notifications	Faster incident response
MQTT integration	Event-driven IoT communication
Advanced sensor fault detection	Detect stuck readings, gradual drift and low-side anomalies
Financial budget management	Predict budget overruns
AI sustainability copilot	Explain consumption through a database-grounded assistant
Production security hardening	Improve protection for sensitive real-world data
Load testing	Verify performance at larger deployment scales
These are future enhancements, not features that should be presented as already implemented.
17. Preparation checklist for tomorrow
Final evaluation readiness
0%
0/13 completed[ ] Open the deployed website and confirm login works
[ ] Check /api/health and /docs
[ ] Memorise the technology stack and architecture
[ ] Understand scrypt, session tokens and RBAC
[ ] Understand Random Forest and Isolation Forest
[ ] Remember the independent forecast WAPE of 3.59%
[ ] Prepare a custom CSV for live forecasting
[ ] Test the Live Monitor anomaly simulation
[ ] Prepare an existing maintenance work order
[ ] Test resident complaint submission and admin status updates
[ ] Verify that reports download successfully
[ ] Keep the local application as a deployment fallback
[ ] Rehearse the five-minute presentation with teammate
Because you are using free Render hosting, open your deployed website before the presentation so that you are not delayed by a cold start.
18. Last-minute revision sheet
If you have very little time, memorise this table.
Question	Quick answer
Project name	Spark Watch
Domain	Resource intelligence and sustainability
Frontend	HTML, CSS, JavaScript, Jinja2
Backend	Python, FastAPI
Server	Uvicorn
Database	PostgreSQL
ORM	SQLAlchemy
Migrations	Alembic
Validation	Pydantic
ML library	Scikit-learn
Forecasting model	Random Forest vs weekday baseline
Anomaly model	Isolation Forest + contextual statistics
Random Forest trees	64
Isolation Forest trees	48
Forecast horizon	30 days
Real-time protocol	WebSocket
Password hashing	scrypt with random salt
Authentication	Revocable bearer sessions
Session lifetime	8 hours
Authorisation	RBAC and tenant scoping
User roles	Admin, facility manager, resident
Database tables	18
Automated tests	20 passed in archived release report
Independent forecast error	3.59% WAPE
Hosting	Render
Source control	GitHub
External AI keys required	None
Main USP	Adaptive forecasting and closed-loop resource operations
Closing speech
Spark Watch is not simply a resource monitoring dashboard. It is an intelligent resource operations platform that combines predictive analytics, real-time monitoring, financial intelligence, community participation and accountable maintenance management.

By converting consumption data into actionable insights, we aim to help organisations move from reactive utility management towards predictive and preventive resource conservation.

Our solution is configurable across different societies, supports multiple methods of data acquisition, and has been deployed using a cloud-hosted application and relational database.

Spark Watch — Monitor smarter. Detect earlier. Consume responsibly.

Final advice: Since you have vibe-coded much of the application, prioritise understanding the architecture, security mechanisms, ML algorithms and complete data flow. Judges are more likely to value a clear explanation of a working feature than memorised technical jargon.

The information in this guide is based on the latest corrected deployment ZIP. The numerical ML results and 20 passing tests are from its archived verification reports, not newly executed tests. I could not independently retrieve your deployed website during this review, so make sure to verify the hosted workflows yourself before the evaluation.
