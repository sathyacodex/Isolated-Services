# import grpc
# from grpc import aio
# from generated import category_pb2, category_pb2_grpc


# async def main():
#     async with aio.insecure_channel("localhost:50052") as channel:
#         stub = category_pb2_grpc.CategoryServiceStub(channel)

#         # CREATE
#         res = await stub.CreateCategory(category_pb2.CreateCategoryRequest(
#             account_id="e1ec70fc-0017-4b75-8f39-9756b79054d6",
#             name="Electronics",
#             description="Electronic Items",
#             parent_id="96605081-57c5-4b92-bc42-65b0e60ec6c0",
#             asset_path="/icon.png"
#         ))
#         print("Created:", res)

#         # READ
#         item = await stub.GetCategory(category_pb2.GetCategoryRequest(id=res.id))
#         print("Fetched:", item)


# if __name__ == "__main__":
#     import asyncio
#     asyncio.run(main())
