# import grpc
# from proto import chat_pb2, chat_pb2_grpc

# def run():
#     with grpc.insecure_channel('localhost:50051') as channel:
#         stub = chat_pb2_grpc.ChatServiceStub(channel)
#         while True:
#             msg = input("💬 Enter message: ")
#             if msg.lower() in ["exit", "quit"]:
#                 break
#             response = stub.SendMessage(chat_pb2.ChatRequest(message=msg))
#             print("🧠 Server Response:", response.reply)

# if __name__ == "__main__":
#     run()
