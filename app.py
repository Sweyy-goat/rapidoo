import os
from flask import Flask, render_template, redirect, url_for, request, flash, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from config import Config

app = Flask(__name__)
app.config.from_object(Config)
db = SQLAlchemy(app)

# ==========================================
# Database Models
# ==========================================

class User(db.Model):
    __tablename__ = 'users'
    user_id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    is_driver = db.Column(db.Boolean, default=False)
    vehicle_details = db.Column(db.String(255), nullable=True)

class Ride(db.Model):
    __tablename__ = 'rides'
    ride_id = db.Column(db.Integer, primary_key=True)
    driver_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False)
    pickup_location = db.Column(db.String(100), nullable=False)
    drop_location = db.Column(db.String(100), nullable=False)
    departure_time = db.Column(db.String(50), nullable=False)
    available_seats = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), default='active') # active, completed, cancelled
    
    driver = db.relationship('User', backref=db.backref('rides_offered', lazy=True))

class Booking(db.Model):
    __tablename__ = 'bookings'
    booking_id = db.Column(db.Integer, primary_key=True)
    ride_id = db.Column(db.Integer, db.ForeignKey('rides.ride_id'), nullable=False)
    rider_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False)
    status = db.Column(db.String(20), default='requested') # requested, accepted, rejected
    
    ride = db.relationship('Ride', backref=db.backref('bookings', lazy=True))
    rider = db.relationship('User', backref=db.backref('my_bookings', lazy=True))


# ==========================================
# Application Routes
# ==========================================

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        phone = request.form['phone']
        password = request.form['password']
        is_driver = 'is_driver' in request.form
        vehicle_details = request.form.get('vehicle_details', '')

        # Simple campus email check
        if not email.endswith('.edu') and not '@college' in email:
            flash('Please use a valid college email address.', 'danger')
            return redirect(url_for('register'))

        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash('Email already registered.', 'danger')
            return redirect(url_for('register'))

        hashed_password = generate_password_hash(password, method='pbkdf2:sha256')
        new_user = User(name=name, email=email, phone=phone, password_hash=hashed_password, 
                        is_driver=is_driver, vehicle_details=vehicle_details)
        
        db.session.add(new_user)
        db.session.commit()
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
        
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        user = User.query.filter_by(email=email).first()
        
        if user and check_password_hash(user.password_hash, password):
            session['user_id'] = user.user_id
            session['user_name'] = user.name
            session['is_driver'] = user.is_driver
            flash('Welcome back!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid email or password.', 'danger')
            
    return render_template('login.html')

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    user = User.query.get(session['user_id'])
    available_rides = Ride.query.filter(Ride.status == 'active', Ride.driver_id != user.user_id, Ride.available_seats > 0).all()
    my_offered_rides = Ride.query.filter_by(driver_id=user.user_id).all()
    my_bookings = Booking.query.filter_by(rider_id=user.user_id).all()
    
    # Received requests for drivers
    received_bookings = []
    if user.is_driver:
        received_bookings = Booking.query.join(Ride).filter(Ride.driver_id == user.user_id, Booking.status == 'requested').all()

    return render_template('dashboard.html', user=user, available_rides=available_rides, 
                           my_offered_rides=my_offered_rides, my_bookings=my_bookings, received_bookings=received_bookings)

@app.route('/offer-ride', methods=['POST'])
def offer_ride():
    if 'user_id' not in session or not session.get('is_driver'):
        flash('Only drivers can offer rides.', 'danger')
        return redirect(url_for('dashboard'))
        
    pickup = request.form['pickup']
    drop = request.form['drop']
    time = request.form['time']
    seats = request.form['seats']
    
    new_ride = Ride(driver_id=session['user_id'], pickup_location=pickup, drop_location=drop, departure_time=time, available_seats=seats)
    db.session.add(new_ride)
    db.session.commit()
    flash('Ride posted successfully!', 'success')
    return redirect(url_for('dashboard'))

@app.route('/book-ride/<int:ride_id>', methods=['POST'])
def book_ride(ride_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    existing_booking = Booking.query.filter_by(ride_id=ride_id, rider_id=session['user_id']).first()
    if existing_booking:
        flash('You have already requested this ride.', 'warning')
        return redirect(url_for('dashboard'))
        
    new_booking = Booking(ride_id=ride_id, rider_id=session['user_id'], status='requested')
    db.session.add(new_booking)
    db.session.commit()
    flash('Ride requested! Waiting for companion approval.', 'success')
    return redirect(url_for('dashboard'))

@app.route('/manage-booking/<int:booking_id>/<string:action>', methods=['POST'])
def manage_booking(booking_id, action):
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    booking = Booking.query.get_or_404(booking_id)
    if booking.ride.driver_id != session['user_id']:
        flash('Unauthorized action.', 'danger')
        return redirect(url_for('dashboard'))
        
    if action == 'accept':
        if booking.ride.available_seats > 0:
            booking.status = 'accepted'
            booking.ride.available_seats -= 1
            flash('Companion request accepted!', 'success')
        else:
            flash('No seats available.', 'danger')
    elif action == 'reject':
        booking.status = 'rejected'
        flash('Request declined.', 'info')
        
    db.session.commit()
    return redirect(url_for('dashboard'))

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully.', 'info')
    return redirect(url_for('login'))


# ==========================================
# Server Initialization
# ==========================================

# Globally initialized context (Executed when Gunicorn imports this module)
with app.app_context():
    db.create_all()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)