import time
from os import listdir

DataTransferReady = 0

Cmd_StartLogging = 0x01
Cmd_SendData = 0x02

Channels = [0, 1, 2] #write channel ID's into here
Channel_Names = ["STM_Systime", "executiontime_10ms", "executiontime_100ms"]
Channel_Data_buildlist = []
Channel_Data = []
Channel_Data_ID = [[] for _ in range(len(Channels))]
Channel_Data = [[] for _ in range(len(Channels))]
DataID = []
LogDataRequestPackage = []
ChannelRates = [100, 100, 10]; # in Hz
channelCounter = [0] * len(Channels)
ChannelDataPackageIDs = []
ChannelRates_ms = [1 / x * 1000 for x in ChannelRates] # in ms
DLCFactorTable = [4, 1, 1]; #defines the DLC multiplyer according to the Channel ID e.g. a uint32 is 4 bytes and gets a 4, a uint16 is 2 bytes and gets a 2
AuxLogSendRate = 5 #Hz frequency with which the auxilary processor is sending the Log Data blocks
LogDataSize = 0 # in Byte
Datapionttemp = 0
Channel_Data_Counter = [0] * len(Channels)

#testparameter
codestarttime = 0
codeendtime = 0
executiontime = 0

i=0
j=0
t=0
z=0
y=0

# for i in range(len(Channels)):
#     j=0
#     Channel_Data_buildlist = []
#     for j in range(int(ChannelRates[i]/AuxLogSendRate)):
#         Channel_Data_buildlist.append(None) # create a list with a number of elements according to the number of data points for the channel

#     Channel_Data.append([Channel_Data_buildlist]) # append the build list as a nested list

for i in range(len(Channels)):
        LogDataSize = LogDataSize + (ChannelRates[i] / AuxLogSendRate) * DLCFactorTable[i] # calculate size of log data package from logging data information

for i in range(int(LogDataSize)):
    LogDataRequestPackage.append(0x00) # create empty array that will act as package to pump out the data of the aux processor
LogDataRequestPackage[0] = Cmd_SendData # insert send data command as first byte so the aux processor knows which transaction has happened yet

LogDataRecievePackage = [None] * int(LogDataSize) # create empty array for reception of log data

#print(Channel_Data)
#print(LogDataSize)
#print(LogDataRequestPackage)
#print(LogDataRecievePackage)

t=0
DataID = 0
while t < 1/AuxLogSendRate * 1000:

    for i in range(len(Channels)):
        channelCounter[i] += 1
        if channelCounter[i] >= ChannelRates_ms[i]:
            channelCounter[i] = 0
            for y in range(DLCFactorTable[i]):
                Channel_Data_ID[i].append(DataID)
                DataID+=1

    t+=1

#print("Channel_Data_ID")
#print(Channel_Data_ID)

Lognum = 0
filelist = ""
filelist = listdir()
filelist = [k for k in filelist if 'log' in k]
Lognum = int(len(filelist))

LogFilename = str()
DataString = str()
LogFilename = "log"+str(Lognum)+".csv"
file = open(LogFilename,"a")
for i in range(len(Channels)):
    DataString = DataString + str(Channel_Names[i]) + ","
DataString = DataString[:-1]
DataString = DataString + "\n"
file.write(DataString)
file.close()

def StartDatalogging():
    NotImplemented
    #spi.xfer2(Cmd_StartLogging, spi_max_rate_hz, 1)
def StopDatalogging():
    NotImplemented
    #spi.xfer2(Cmd_StopDatalogging, spi_max_rate_hz, 1)

print("You can type the followinjg commands")
print("Start_Datalogging", "Stop_Datalogging", "DEBUG_SimulateDataReady", "exit")

while(1):

    terminalcommand = input("Enter Command: ")
    if terminalcommand == "Start_Datalogging":
        StartDatalogging()
        print("Datalogging Started")
    elif terminalcommand == "Stop_Datalogging":
        StopDatalogging()
        print("Datalogging Stopped")
    elif terminalcommand == "DEBUG_SimulateDataReady":
        DataTransferReady = 1
    elif terminalcommand == "Stop_Datalogging":
        print("Exiting program.")
        break
    else:
        print("Unknown command. Please try again.")

#codestarttime = time.time_ns()

    if DataTransferReady:
        #LogDataRecievePackage = spi.xfer2(LogDataRequestPackage, spi_max_rate_hz, 1)
        # simulate recieved data
        temp=0
        for i in range(len(LogDataRecievePackage)):
            LogDataRecievePackage[i] = temp
            temp +=1

        DataTransferReady = 0

        for i in range(len(Channels)):
            y = 0
            for y in range(len(Channel_Data_ID[i])):
                DataExtractorID = Channel_Data_ID[i][y]
                Channel_Data[i].append(LogDataRecievePackage[DataExtractorID])

        #print("Channel_Data")
        #print(Channel_Data)

        #process DLC and channel data
        for i in range(len(Channel_Data)):
            y=0
            z=0
            while y < (len(Channel_Data[i])):
                for j in range(DLCFactorTable[i]):
                    Datapionttemp = Datapionttemp | Channel_Data[i][y] << (8 * (DLCFactorTable[i]-(j+1))) # we or the existing value with itself and the next data point bitsifted to the left this lets us copy the the byte to the correct position in the final value the -1 is so that when the dlc 1 is, the value doesnt get shifted at all
                    y += 1
                Channel_Data[i][z] = Datapionttemp
                Datapionttemp = 0
                z+=1
            Channel_Data[i] = Channel_Data[i][0:z]

        t=0
        DataWritten = 0
        DataID = 0
        DataString = str()
        Channel_Data_Counter = [0] * len(Channels)
        while t < 1/AuxLogSendRate * 1000:

            for i in range(len(Channels)):
                channelCounter[i] += 1

                if channelCounter[i] >= ChannelRates_ms[i]:
                    DataWritten = 1
                    channelCounter[i] = 0
                    DataString = DataString + str(Channel_Data[i][Channel_Data_Counter[i]])+","
                    Channel_Data_Counter[i] += 1

            if DataWritten == 1:
                DataString = DataString[:-1]
                DataString = DataString + "\n"
                DataWritten = 0

            t+=1

        file = open(LogFilename,"a")
        file.write(DataString)
        file.close() # maybe file close cant be called that frequently and needs to be moved to some brown out or finished run condition

        Channel_Data = [[] for _ in range(len(Channels))] #Clear channel data list



        #codeendtime = time.time_ns()
        #executiontime = (codeendtime - codestarttime) / 1000000

        #print("executiontime " + str(executiontime))



        # k=0
        # y=0
        # channelratefaktortemp = 0
        # previousdataratetemp = ChannelRates[y]
        # while i < int(LogDataSize): # we want to stay in the loop until all values have been processed

        #     if previousdataratetemp != ChannelRates[y]:
        #         channelratefaktortemp = previousdataratetemp / ChannelRates[y]

        #     if k < channelratefaktortemp: # if k smaller, we know that there is a different channel rate but we hvaent hit the data point yet, therfore we want reset y so that we go back to the first dlc and increment k because we are at the next set of data points
        #         y=0
        #         k+=1

        #     for j in range(DLCFactorTable[y]): # we want to call this loop as often as is required to get 1 complete value out of the data package
        #         Datapionttemp = Datapionttemp | LogDataRecievePackage[i] << (8 * (DLCFactorTable[y]-1)) # we or the existing value with itself and the next data point bitsifted to the left this lets us copy the the byte to the correct position in the final value the -1 is so that when the dlc 1 is, the value doesnt get shifted at all
        #         i+=1
                
        #     Channel_Data[y][k] = Datapionttemp # write temporary variable to data channel
        #     Datapionttemp = 0 # reset temporary variable
        #     previousdataratetemp = ChannelRates[y]

        #     y += 1 # when we are finsihed building the value we want to go to the next channels dlc value
        #     if y>len(DLCFactorTable): # if we ran through all DLC's we want to start again since we are at the first channels dlc again (y=0) and we want to write to the next point in the data channel (k+1)
        #         y=0
        #         k +=1
        #     #i = i+j # we have to jump forward in the data package by the amount of values that has been processed
