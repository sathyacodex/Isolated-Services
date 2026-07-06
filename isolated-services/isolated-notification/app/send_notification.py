# app/send_notification.py

from pyfcm import FCMNotification
import requests
import boto3
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from app.email_template import render_email_template
from app.env_reader import env
from fcm_reader.fcm import write_fcm_json

SMS_API_ID = env.SMS_API_ID
AWS_REGION = env.AWS_REGION

fcm_json_path = write_fcm_json()

fcm_client = FCMNotification(
    service_account_file=fcm_json_path,
    project_id=env.FCM_PROJECT_ID,

)

class SMSSender:
    def __init__(self):
        self.base_url = env.GTI_SMS_URL
        self.username = env.GTI_SMS_USERNAME
        self.password = env.GTI_SMS_PASSWORD
        self.source = env.GTI_SMS_SOURCE
        
    def get_otp_message(self,notification_data, template="default"):
        templates = {
            "default": f"OTP request for {env.APP_NAME} is {notification_data.get('message')}",
            env.TEMPLATE: f"Hello, OTP request for {env.APP_NAME} is {notification_data.get('message')}. Visit {env.WEBSITE_URL} for support."
        }
        
        return templates.get(template, templates["default"])

    def send_sms(self, destination, message):
        try:
            # Construct the URL with parameters
            data = {
                'username': self.username,
                'password': self.password,
                'destination': destination,
                'source': self.source,
                'message': message
            }
            
            print(f'Sending SMS to {destination} with message: {message}')
            print(f'SMS send url params: {data}')
            # Send the request
            response = requests.post(self.base_url, json=data, timeout=10)
            print(f'SMS send url:{response.url}, response: {response.status_code}, {response.text}')
            
            return {
                'success': response.status_code == 200,
                'status_code': response.status_code,
                'response': response.text,
                'url': response.url
            }
            
        except requests.exceptions.RequestException as e:
            return {
                'success': False,
                'error': str(e)
            }


async def send_notification(notification_data: dict):
    print(notification_data, flush=True)
    try:
        n_type = notification_data.get("notification_type")
        print(f"[Worker] Sending {n_type} notification", flush=True)

        # PUSH — Clean title + body only

        if n_type == "PUSH":
            fcm_token = notification_data.get("fcm_token")
            title = notification_data.get("title", "Notification")
            body = notification_data.get("message", "")

            if not fcm_token:
                print("[FCM] No token → skipped", flush=True)
                return {"status": "skipped"}
            print(fcm_client, "fcm client", flush=True)
            result = fcm_client.notify(
                fcm_token=fcm_token,
                notification_title=title,
                notification_body=body,
                android_config={"notification": {"sound": "default"}},
                apns_config={"payload": {"aps": {"sound": "default"}}},
            )
            return result

        # SMS
        elif n_type == "SMS":
            print("inside SMS type", flush=True)
            phone = notification_data.get("phone_number")
            message = notification_data.get("message", "")
            country_code = notification_data.get("country_code", "")
            phonenum = f"{country_code}{phone}"
            resp = requests.post(
                url=f"https://{SMS_API_ID}.execute-api.{AWS_REGION}.amazonaws.com/dev/whatsapp/send-otp",
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": env.SMS_API_KEY,
                },
                json={
                    "sender_id": env.SMS_SENDER_ID,
                    "message": message,
                    "phone_number": phonenum,
                },
            )

            return resp.json()
        
        # OTP
        elif n_type == "OTP":
            sms_sender = SMSSender()
            otp_message = sms_sender.get_otp_message(notification_data, template=env.TEMPLATE)
            destination = notification_data.get("phone_number")
            destination = destination.replace("+","").replace("-","").replace(" ","")
            response = sms_sender.send_sms(destination, otp_message)
            # print("inside OTP type", flush=True)
            # phone = notification_data.get("phone_number")
            # country_code = notification_data.get("country_code", "")
            # phonenum = f"{country_code}{phone}"
            # resp = requests.post(
            #     url=f"https://{SMS_API_ID}.execute-api.{AWS_REGION}.amazonaws.com/dev/whatsapp/send-otp",
            #     headers={
            #         "Content-Type": "application/json",
            #         "x-api-key": env.SMS_API_KEY,
            #     },
            #     json={
            #         "sender_id": env.SMS_SENDER_ID,
            #         "message": f"OTP request for {env.APP_NAME} is {notification_data.get('message')}",
            #         "phone_number": phonenum,
            #     },
            # )
            # return resp.json()

        # EMAIL
        elif n_type == "EMAIL":
            email = notification_data.get("email_to")
            if not email:
                raise ValueError("email missing")

            otp = notification_data.get("message")  # Only OTP comes here

            ses = boto3.client(
                "ses",
                region_name=env.AWS_REGION,
                aws_access_key_id=env.SES_ACCESS_KEY,
                aws_secret_access_key=env.SES_SECRET_KEY,
            )

            # html = render_email_template(
            #     "email_template.html",
            #     {
            #         "app_name": env.APP_NAME,
            #         "otp": otp,
            #     },
            # )
            
            template = notification_data.get("data", {}).get("template", "email_template.html")
            mobile_number = notification_data.get("data", {}).get("mobile_number", "")
            onboarding_datetime = notification_data.get("data", {}).get("onboarding_datetime", "")
            password = notification_data.get("data", {}).get("password", "")
            name = notification_data.get("data", {}).get("name","")

            subject = notification_data.get("title") or "OTP Verification"

            html = render_email_template(
                template,
                {
                    "app_name": env.APP_NAME,
                    "website_url": env.WEBSITE_URL,
                    "support_email": env.SUPPORT_EMAIL,
                    "portal_url": env.PORTAL_URL,
                    "otp": otp,
                    "pass_code": otp,
                    "mobile_number": mobile_number,
                    "onboarding_datetime": onboarding_datetime,
                    "password": password,
                    "email": email,
                    "name": name
                },
            )
            msg = MIMEMultipart()
            msg["From"] = env.FROM_EMAIL
            msg["To"] = email
            # msg["Subject"] = f"{env.APP_NAME} - OTP Verification"
            msg["Subject"] = f"{env.APP_NAME} - {{subject}}".format(subject=subject)
            msg.attach(MIMEText(html, "html"))

            response = ses.send_raw_email(
                Source=env.FROM_EMAIL,
                Destinations=[email],
                RawMessage={"Data": msg.as_string()},
            )

            return response


    except Exception as e:
        print(f"[Worker] ERROR: {e}", flush=True)
        raise
