
# index out of range error

import spidev
import time
import RPi.GPIO as GPIO
GPIO.setmode(GPIO.BCM) # set pin numbering to be according to pin number on Board
#from os import listdir
from threading import Thread
import csv
import os
#import numpy as np

TRUE = 1
FALSE = 0

DataTransferReady = 0

def doIfLow(DataNotReadyPin): #callback function when GPIO falling event is detected, runs in parallel to main code
    global DataTransferReady
    DataTransferReady = 1
    #return DataTransferReady

# Ereignis deklarieren für DataNotReadyLine
DataNotReadyPin = 25
GPIO.setup(DataNotReadyPin, GPIO.IN)
GPIO.add_event_detect(DataNotReadyPin, GPIO.FALLING, callback = doIfLow, bouncetime = 1) #create event that triggers when DataNotReadyPin gets a falling egde

#SPI Bus 0 and first device

Logbus = 0
Logdevice = 0
RTbus = 1
RTdevice = 0
cshigh = 0
bits_per_word = 8
threewire = 0
spi_fast_rate_hz = 5000000
spi_slow_rate_hz = 1000000
lsbfirst = 0

spi2 = spidev.SpiDev(Logbus, Logdevice)
spi2.max_speed_hz = spi_fast_rate_hz
spi2.mode = 0b00
spi2.open(Logbus, Logdevice)

spi1 = spidev.SpiDev(RTbus, RTdevice)
spi1.max_speed_hz = spi_fast_rate_hz
spi1.mode = 0b00
spi1.open(RTbus, RTdevice)

# Aux Processor Commands defined as tuples because they cant change
# Had the problem that those values when defined as lists would randomly and unexplicably change
# maybe spi xfer functions has some weird behavior here
CMD_STRTLOG = (2,)
CMD_SNDDATA = (1,)
CMD_STPLOG = (3,)

CMD_STRTRT = (5,)
CMD_SNDDATART = (4,)
CMD_STPRT = (6,)


# This function is for reading the log config file
logconfig_text = str()

#file = open("logconfig.csv","r")
file = open(os.path.join(os.path.dirname(__file__), 'logconfig.csv'), 'r')
logconfig_text = file.read()
rows = []
for line in logconfig_text.splitlines():
    # Zeile in Elemente splitten, Leerzeichen entfernen und zu Liste hinzufügen
    rows.append([item.strip() for item in line.split(',')])
LogFileAppendix = rows[0]
Channels = list(map(int,rows[1])) #write channel ID's into here
Channel_Names = rows[2]
ChannelRates = list(map(int,rows[3])) # in Hz
DLCFactorTable = list(map(int,rows[4])) #defines the DLC multiplyer according to the Channel ID e.g. a uint32 is 4 bytes and gets a 4, a uint16 is 2 bytes and gets a 2
LogDataGains = list(map(int,rows[5]))
LogDataOffsets = list(map(int,rows[6]))


AuxLogSendRate = 5 #Hz frequency with which the auxilary processor is sending the Log Data blocks
#Arbeitsparameter Datalogging
Channel_Data_buildlist = []
Channel_Data = []
Channel_Data_ID = [[] for _ in range(len(Channels))]
Channel_Data = [[] for _ in range(len(Channels))]
DataID = []
LOGDATAREQPACK = []
channelCounter = [0] * len(Channels)
ChannelDataPackageIDs = []
ChannelRates_ms = [1 / x * 1000 for x in ChannelRates] # in ms

Datapionttemp = 0
LogFilename = str()

#testparameter
codestarttime = 0
codeendtime = 0
executiontime = 0

#Zählvariablen
i=0
j=0
t=0
z=0
y=0

LogDataSize = 0 # in Byte
for i in range(len(Channels)):
    LogDataSize = LogDataSize + (ChannelRates[i] / AuxLogSendRate) * DLCFactorTable[i] # calculate size of log data package from logging data information

# create log data request dummy data defined as tuple because they cant change
# Had the problem that those values when defined as lists would randomly and unexplicably change
# maybe spi xfer functions has some weird behavior here
LOGDATAREQPACK = (0,) * int(LogDataSize)

LogDataRecievePackage = [None] * int(LogDataSize) # create empty array for reception of log data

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
    
def InitLogFile():
    filelist = ""
    Lognum = 0
    DataString = str('')
    filelist = os.listdir()
    filelist = [k for k in filelist if str(LogFileAppendix[0]) + "_log_run" in k]
    Lognum = int(len(filelist))
    LogFilename = str(LogFileAppendix[0]) + "_log_run" + str(Lognum) + ".csv"
    file = open(LogFilename,"a")
    for i in range(len(Channels)):
        DataString = DataString + str(Channel_Names[i]) + ","
    DataString = DataString[:-1]
    DataString = DataString + "\n"
    for i in range(len(LogDataGains)):
        DataString = DataString + str(LogDataGains[i]) + ","
    DataString = DataString[:-1]
    DataString = DataString + "\n"
    for i in range(len(LogDataOffsets)):
        DataString = DataString + str(LogDataOffsets[i]) + ","
    DataString = DataString[:-1]
    DataString = DataString + "\n"
    for i in range(len(ChannelRates)):
        DataString = DataString + str(ChannelRates[i]) + ","
    DataString = DataString[:-1]
    DataString = DataString + "\n"
    file.write(DataString)
    file.close()
    return LogFilename

# maybe create log file only after log start command has been set


def StartDatalogging():
    global LogFilename
    global DataLoggingStarted
    LogFilename = InitLogFile()
    spi2.xfer2(CMD_STRTLOG, spi_slow_rate_hz, 1)
    DataLoggingStarted = TRUE
    
def StopDatalogging():
    spi2.xfer2(CMD_STPLOG, spi_slow_rate_hz, 1)

def StartRealtime():
    spi1.xfer2(CMD_STRTRT, spi_slow_rate_hz, 1)
    DataLoggingStarted = TRUE
    
def StopRealtime():
    spi1.xfer2(CMD_STPRT, spi_slow_rate_hz, 1)

#spi.xfer2(Cmd_StartLogging, spi_max_rate_hz, 1)
#spi.xfer2(Cmd_StartLogging, spi_max_rate_hz, 1)

# Terminal Interface
# print("You can type the followinjg commands")
# print("Start_Datalogging", "Stop_Datalogging", "exit","DEBUG_SimulateDataReady")
def terminalinputthreaded():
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
        elif terminalcommand == "Start_Realtime":
            StartRealtime()
            print("Realtime Started")      
        elif terminalcommand == "Stop_Realtime":
            StopRealtime()
            print("Realtime Stopped")           
        else:
            print("Unknown command. Please try again.")

thread_1 = Thread(target=terminalinputthreaded)    
thread_1.start()

DataLoggingStarted = FALSE

# def RealtimeData():
#     while(1):
#         terminalcommand = input("Enter Command: ")
#         if terminalcommand == "Start_Datalogging":
#             StartDatalogging()
#             print("Datalogging Started")
#         elif terminalcommand == "Stop_Datalogging":
#             StopDatalogging()
#             print("Datalogging Stopped")
#         elif terminalcommand == "DEBUG_SimulateDataReady":
#             DataTransferReady = 1
#         else:
#             print("Unknown command. Please try again.")

# thread_2 = Thread(target=RealtimeData)    
# thread_2.start()


while(1):

    if DataTransferReady == TRUE & DataLoggingStarted == TRUE:
        codestarttime = time.time_ns()
        LogDataRecievePackage = spi2.xfer2(LOGDATAREQPACK, spi_fast_rate_hz, 1)
        spi2.xfer2(CMD_SNDDATA, spi_fast_rate_hz, 1)
        DataTransferReady = 0

        # reconstructing the individual data channels, logik is as follows channels are logged consecutivly from the highest rate channel down to the lowest rate channel 
        # and then in the order they are defined in the Channel array. e.g 3 channels 0 and 1 @ 100hz and 2 @ 50 Hz then we have channel0.Value, Channel1.value, channel0.Value, Channel1.value, channel2.value
        
        #codestarttime = time.time_ns()

        # This function takes the precalulated Data pointer and moves the Datapoints from the recieved data block to a sublist construct
        Channel_Data = [[] for _ in range(len(Channels))] #Clear channel data list
        for i in range(len(Channels)):
            y = 0
            for y in range(len(Channel_Data_ID[i])):
                DataExtractorID = Channel_Data_ID[i][y]
                Channel_Data[i].append(LogDataRecievePackage[DataExtractorID])

        #This function processes the DLC and from that it creates actual data points from miultiple bytes of data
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


        # this function takes the channel data sublist construct and writes all datapoints of one time point into a string. these get then written to the csv file
        t=0
        DataWritten = 0
        DataID = 0
        DataString = str()
        Channel_Data_Counter = [0] * len(Channels)
        channelCounter = [0] * len(Channels)
        while t < 1/AuxLogSendRate * 1000:

            for i in range(len(Channels)):
                channelCounter[i] += 1 #zählt eigene counter für die einzelnen Channel für jeden zeitstep

                if channelCounter[i] >= ChannelRates_ms[i]: # wenn ein channelcounter groß genug ist dann sollen die daten an diesen zeitpunkt geschrieben werden
                    DataWritten = 1
                    channelCounter[i] = 0 # resettieren des channelcounter da daten für den zeitstep geschrieben wurden
                    DataString = DataString + str(Channel_Data[i][Channel_Data_Counter[i]])+","
                    Channel_Data_Counter[i] += 1

            if DataWritten == 1:
                DataString = DataString[:-1]
                DataString = DataString + "\n"
                DataWritten = 0

            t+=1

        #add pi local channel, eventually need to add full toolchain for logging of onboard paramters and syncing
        DataString = DataString[:-2]
        DataString = DataString + str(executiontime) + "\n"
        
        # Here we write the previosly created data string to the file
        file = open(LogFilename,"a")
        file.write(DataString)
        file.close() # maybe file close cant be called that frequently and needs to be moved to some brown out or finished run condition

        codeendtime = time.time_ns()
        executiontime = (codeendtime - codestarttime)/1000000 # in ms
        #print(executiontime)