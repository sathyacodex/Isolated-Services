from enum import Enum


class Gender(str, Enum):
    MALE = "MALE"
    FEMALE = "FEMALE"
    OTHER = "OTHER"

class UserStatus(str, Enum):
    ONLINE = "ONLINE"
    OFFLINE = "OFFLINE"
    AWAY = "AWAY"
    IN_CHAT = "IN_CHAT"

class AccountStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CREATED = "CREATED"

class AddressType(str, Enum):
    PERMANENT = "PERMANENT"
    TEMPORARY = "TEMPORARY"

class KycStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"

class PaymentType(str, Enum):
    PREPAID = "PREPAID"
    POSTPAID = "POSTPAID"

class PaymentMethod(str, Enum):
    CARD = "CARD"
    BANK = "BANK"
    WALLET = "WALLET"
    INSURANCE = "INSURANCE"    

class RepeatType(str, Enum):
    ONE_TIME = "ONE_TIME"
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"
    YEARLY = "YEARLY"

class Status(str,Enum):
    ACCEPTED="ACCEPTED"
    PENDING="PENDING"
    REJECTED="REJECTED"

class ReportType(str,Enum):
    PRISCRIPTION="PRISCRIPTION"
    DIAGNOSIS="DIAGNOSIS"
    LAB_REPORT="LAB_REPORT"
    HEALTH_RECORD="HEALTH_RECORD"
    OTHER="OTHER"

class FuelType(str, Enum):
    PETROL = "PETROL"
    DIESEL = "DIESEL"
    ELECTRIC = "ELECTRIC"
    CNG = "CNG"
    LPG = "LPG"
    HYBRID = "HYBRID"

class OwnershipType(str, Enum):
    OWNED = "OWNED"
    RENTED = "RENTED"

class KycType(str, Enum):
    LICENCE = "LICENCE"
    CERTIFICATE = "CERTIFICATE"
    GOVT_ID = "GOVT_ID"
    OTHER = "OTHER"


class CommunicationMode(str, Enum):
    CHAT = "CHAT"
    VOICE = "AUDIO"
    VIDEO = "VIDEO"